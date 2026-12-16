"""DrCell1 file-format I/O: ``_RAW.mat`` / ``_TS.mat`` readers.

Port of ``shared/File_import/read_mat.m`` (the function DrCell1's GUI
calls), reduced to the *reading* side and generalised for partial
loads of large v7.3 files:

* both MATLAB levels are supported — v7 (``scipy.io.loadmat``) and
  v7.3 / HDF5 (``h5py``; MATLAB >= 7.3 writes MAT-files as HDF5 with
  dimensions transposed and strings as references into ``#refs#``);
* the historical ``temp`` wrapper (``read_mat.m:46-48``:
  "extra unpacking needed for some old files") is unwrapped;
* **RAW** files (fields ``M, T, SaRa, rec_dur, EL_NUMS, EL_NAMES,
  nr_channel, …``) can be loaded partially — a time range and a
  channel subset — because HD-MEA RAW files reach gigabytes
  (the 3brain/Japan test files) and the sandbox has 1 CPU / little RAM.
  ``M`` is cast to ``float32`` exactly like ``read_mat.m:64``
  (``RAW.M = single(temp.M)``);
* **TS** files (``SPIKEZ.TS`` spike-time matrix in seconds, 0-padded,
  one column per electrode, plus ``AMP`` amplitudes and ``PREF``
  metadata) are loaded fully (they are small); the raw "signal" is
  *reconstructed lazily* the way ``read_mat.m:183-196`` does it
  (amplitude stems at ``ceil(TS*SaRa)+1``) so the signal views have
  something to draw — DrCell1 materialises that matrix immediately,
  DrCell2 defers it until a view actually needs it.

Numerical fidelity notes (details: ``docs/numerics-validation.md``):

* TS values are used as stored (seconds); per channel the non-zero
  entries are taken **and sorted** — ``read_mat.m`` does not sort, but
  DrCell1's burst detection requires ascending spike trains and
  ``mea-drug-effect-workflow`` sorts explicitly, so sorting here
  matches the behaviour of every consumer;
* the reconstruction indexing ``ceil(TS*SaRa)+1`` (1-based MATLAB)
  becomes ``ceil(TS*fs)`` 0-based — the same sample;
* spikes at or beyond ``rec_dur`` are dropped from the reconstruction
  (MATLAB would raise an index error / silently grow the matrix).
"""

from __future__ import annotations

import math
import os

import numpy as np

__all__ = ["Recording", "read_drcell_mat", "reconstruct_raw_from_spikes",
           "electrode_layout"]


# ---------------------------------------------------------------------------
# The recording object shared by all views / analyses
# ---------------------------------------------------------------------------

class Recording:
    """One imported MEA recording (raw and/or spikes).

    Attributes
    ----------
    fs : float
        Sampling rate [Hz].
    n_channels : int
        Number of electrodes in this recording.
    duration : float
        Duration of the *loaded* window [s].
    t0 : float
        Start time of the loaded window within the file [s] (0 for full
        loads; > 0 for partial RAW loads).
    full_duration : float
        Duration of the whole file [s].
    raw : np.ndarray | None
        ``(n_channels, n_samples)`` float32 raw signal of the loaded
        window, or ``None`` when unavailable.  For TS-only files this
        is materialised lazily (amplitude stems) on first access.
    spikes : list[np.ndarray]
        Sorted spike times [s, file time base] per channel.
    amplitudes : list[np.ndarray]
        Spike amplitudes per channel (1.0 when unknown).
    el_nums, el_names : electrode numbers / labels.
    kind : "raw" | "ts"
    path : source file path.
    layout : list[tuple[int, int]]
        ``(row, col)`` grid position per channel.
    grid_shape : tuple[int, int]
        Dimensions of the layout grid.
    features : dict[str, np.ndarray]
        Per-electrode statistics for the feature map.
    """

    def __init__(self, fs, n_channels, duration, spikes, amplitudes=None,
                 raw=None, el_nums=None, el_names=None, kind="ts",
                 path="", t0=0.0, full_duration=None, fileinfo=""):
        self.fs = float(fs)
        self.n_channels = int(n_channels)
        self.duration = float(duration)
        self.full_duration = (float(full_duration)
                               if full_duration is not None
                               else self.duration)
        self.t0 = float(t0)
        self._raw = raw
        self._raw_built = raw is not None
        self.spikes = [np.asarray(s, dtype=float).ravel()
                       for s in spikes]
        self.amplitudes = (
            [np.asarray(a, dtype=float).ravel() for a in amplitudes]
            if amplitudes is not None
            else [np.ones(len(s)) for s in self.spikes])
        self.el_nums = (np.asarray(el_nums, dtype=int).ravel()
                        if el_nums is not None
                        else np.arange(1, self.n_channels + 1))
        if el_names is None:
            self.el_names = [f"EL {n}" for n in self.el_nums]
        else:
            names = [str(x) for x in np.asarray(
                el_names, dtype=object).ravel()]
            self.el_names = (names if len(names) == self.n_channels
                             else [f"EL {n}" for n in self.el_nums])
        self.kind = kind
        self.path = path
        self.fileinfo = fileinfo
        self.filter_applied = ""
        self.layout, self.grid_shape = electrode_layout(
            self.el_nums, self.n_channels)
        self.features = self._basic_features()

    # -- lazy raw (TS recordings reconstruct amplitude stems) -----------
    @property
    def raw(self):
        if self._raw is None and not self._raw_built:
            self._raw = reconstruct_raw_from_spikes(
                self.spikes, self.amplitudes, self.fs, self.full_duration)
            self._raw_built = True
        return self._raw

    @raw.setter
    def raw(self, value):
        self._raw = value
        self._raw_built = True

    @property
    def has_raw(self) -> bool:
        return self._raw is not None or (
            not self._raw_built and self.kind == "ts" and self.n_channels)

    @property
    def t(self) -> np.ndarray:
        """Time base of the loaded window [s].

        Window-relative (0-based), like a freshly loaded DrCell
        recording — spike detection on a loaded slice produces
        window-relative times too.  ``t0`` records where the window
        sits inside the source file (status bar only).
        """
        n = (self._raw.shape[1] if self._raw is not None
             else int(round(self.duration * self.fs)))
        return np.arange(n) / self.fs

    @property
    def name(self) -> str:
        return os.path.basename(self.path) if self.path else "(unsaved)"

    def drop_raw(self):
        """Free the raw matrix (TS recordings can rebuild it)."""
        self._raw = None
        self._raw_built = self.kind != "ts"

    def _basic_features(self) -> dict:
        dur = self.duration if self.duration > 0 else 1.0
        feats = {
            "Firing rate [Hz]": np.array(
                [len(s) / dur for s in self.spikes]),
            "Spikes per electrode": np.array(
                [len(s) for s in self.spikes], dtype=float),
        }
        amps = [a[a != 0] if len(a) else a for a in self.amplitudes]
        feats["Mean |amplitude|"] = np.array(
            [float(np.mean(np.abs(a))) if len(a) else 0.0 for a in amps])
        return feats


# ---------------------------------------------------------------------------
# Electrode layout
# ---------------------------------------------------------------------------

def electrode_layout(el_nums, n_channels: int):
    """Grid positions for the electrodes of a recording.

    Classic 60-electrode MCS MEAs number electrodes ``row*10 + col``
    (rows 1-8, columns 1-8, the four corners absent — the default
    ``EL_NUMS`` in ``read_mat.m:117``).  Files that use such numbers
    (e.g. 12, 13, … 87) are mapped onto that 8x8 grid; anything else
    (e.g. the sequential 1…64 of the Japan test file, or 16-well
    layouts) is arranged row-major into a near-square grid.

    Returns ``(layout, grid_shape)`` with ``layout[k] = (row, col)``.
    """
    nums = np.asarray(el_nums, dtype=int).ravel()
    if len(nums) == n_channels and n_channels > 0 and \
            np.all((nums >= 11) & (nums <= 88)) and \
            np.all((nums % 10 >= 1) & (nums % 10 <= 8)) and \
            np.all((nums // 10 >= 1) & (nums // 10 <= 8)):
        layout = [(int(n // 10) - 1, int(n % 10) - 1) for n in nums]
        shape = (8, 8)
    else:
        ncols = int(math.ceil(math.sqrt(n_channels)))
        nrows = int(math.ceil(n_channels / ncols)) if n_channels else 1
        layout = [(k // ncols, k % ncols) for k in range(n_channels)]
        shape = (max(nrows, 1), max(ncols, 1))
    return layout, shape


# ---------------------------------------------------------------------------
# v7.3 (HDF5) helpers
# ---------------------------------------------------------------------------

def _is_v73(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            header = fh.read(128).decode("latin-1", errors="replace")
        return "MATLAB 7.3" in header or header.startswith("MATLAB 7.3")
    except OSError:
        return False


def _h5_decode(ref, h5file):
    """Decode a MATLAB char array stored via an HDF5 reference."""
    try:
        raw = h5file["#refs#"][ref][()]
    except (KeyError, TypeError):
        return ""
    arr = np.asarray(raw).ravel()
    if arr.dtype.kind in "US":
        # h5py hands variable-length strings over as (arrays of) numpy
        # str/bytes scalars — extract the elements explicitly.  str() on
        # the array itself would give its *repr* ("[b'EL 1']"), and
        # bytes need decoding.
        if arr.size == 1:
            first = arr[0]
            return (first.decode("utf-8", "replace")
                    if isinstance(first, bytes) else str(first))
        parts = [x.decode("utf-8", "replace") if isinstance(x, bytes)
                 else str(x) for x in arr]
        return "".join(parts)
    return "".join(chr(int(c)) for c in arr if int(c))


def _scalar(obj):
    """MATLAB 1x1 numeric -> python scalar."""
    arr = np.asarray(obj).ravel()
    return float(arr[0]) if arr.size else 0.0


# ---------------------------------------------------------------------------
# The reader (port of read_mat.m, reading side)
# ---------------------------------------------------------------------------

def read_drcell_mat(path, time_range=None, channels=None,
                    dtype=np.float32):
    """Load a DrCell ``_RAW.mat`` or ``_TS.mat`` file.

    Parameters
    ----------
    path : str
        The .mat file.
    time_range : (float, float) | None
        ``(start_s, end_s)`` window to load from a RAW file (``None``
        = everything; the Japan/3brain RAW files are gigabytes — load a
        slice).  Ignored for TS files.
    channels : sequence[int] | None
        0-based channel indices to load from a RAW file (``None`` =
        all).
    dtype : numpy dtype
        Storage dtype of the raw matrix (``read_mat.m`` casts to
        ``single`` → float32 default).

    Returns
    -------
    Recording
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    if _is_v73(path):
        return _read_v73(path, time_range, channels, dtype)
    return _read_v7(path, time_range, channels, dtype)


def _read_v7(path, time_range, channels, dtype):
    import scipy.io as sio

    mat = sio.loadmat(path, squeeze_me=True, struct_as_record=False)
    temp = mat.get("temp", None)
    # historical wrapper (read_mat.m:46-48)
    while isinstance(temp, np.ndarray) and temp.dtype == object \
            and temp.size == 1:
        temp = temp.flat[0]
    if temp is None:
        # some files store the fields at top level
        for key in ("M", "SPIKEZ"):
            if key in mat:
                temp = mat[key]
                break
    if temp is None:
        raise ValueError(f"{path}: no 'temp' struct, 'M' or 'SPIKEZ' — "
                         "not a DrCell RAW/TS file?")

    if hasattr(temp, "M"):                                    # RAW file
        return _recording_from_raw(
            M=np.asarray(temp.M),
            fs=_get(temp, "SaRa", 0.0),
            rec_dur=_get(temp, "rec_dur", 0.0),
            el_nums=_get(temp, "EL_NUMS", None),
            el_names=_get(temp, "EL_NAMES", None),
            path=path, time_range=time_range, channels=channels,
            dtype=dtype, fileinfo=_get(temp, "fileinfo", ""),
            kind="raw")
    if hasattr(temp, "SPIKEZ"):                               # TS file
        return _recording_from_spikes_struct(
            spikez=temp.SPIKEZ, path=path, kind="ts")
    raise ValueError(f"{path}: 'temp' has neither M nor SPIKEZ")


def _read_v73(path, time_range, channels, dtype):
    import h5py

    with h5py.File(path, "r") as f:
        grp = f["temp"] if "temp" in f else f
        if "M" in grp:                                        # RAW file
            M = grp["M"]     # HDF5 shape (n_ch, n_samples) — transposed
            fs = _scalar(grp["SaRa"][()])
            rec_dur = _scalar(grp["rec_dur"][()])
            el_nums = np.asarray(grp["EL_NUMS"][()]).ravel()
            try:
                el_names = [_h5_decode(r, f)
                            for r in np.asarray(
                                grp["EL_NAMES"][()]).ravel()]
            except (KeyError, OSError):
                el_names = None
            return _recording_from_raw(
                M=M, fs=fs, rec_dur=rec_dur, el_nums=el_nums,
                el_names=el_names, path=path, time_range=time_range,
                channels=channels, dtype=dtype, fileinfo="",
                kind="raw", h5py_transposed=True)
        if "SPIKEZ" in grp:                                   # TS file
            spikez = grp["SPIKEZ"]
            return _recording_from_spikes_struct(
                spikez=spikez, path=path, kind="ts", h5=f)
        raise ValueError(f"{path}: no 'M' or 'SPIKEZ' dataset")


# -- RAW -------------------------------------------------------------------

def _recording_from_raw(M, fs, rec_dur, el_nums, el_names, path,
                        time_range, channels, dtype, fileinfo, kind,
                        h5py_transposed=False):
    """Build a Recording from a raw matrix (v7 array or h5py dataset)."""
    if h5py_transposed:
        n_ch_total, n_samples = M.shape
        m_is_ch_major = True
    else:
        n_samples, n_ch_total = np.shape(M)
        m_is_ch_major = False

    if channels is None:
        ch_idx = np.arange(n_ch_total)
    else:
        ch_idx = np.asarray(channels, dtype=int).ravel()
        ch_idx = ch_idx[(ch_idx >= 0) & (ch_idx < n_ch_total)]
        if len(ch_idx) == 0:
            raise ValueError("channel selection is empty")

    if time_range is None:
        i0, i1 = 0, n_samples
    else:
        t0, t1 = float(time_range[0]), float(time_range[1])
        i0 = int(max(0, np.floor(t0 * fs)))
        i1 = int(min(n_samples, np.ceil(t1 * fs)))
        if i1 <= i0:
            raise ValueError(f"empty time range {time_range}")

    if m_is_ch_major:
        block = M[ch_idx, i0:i1]            # (n_ch, n_samples)
        raw = np.ascontiguousarray(block, dtype=dtype)
    else:
        block = M[i0:i1, :][:, ch_idx]      # (n_samples, n_ch)
        raw = np.ascontiguousarray(block.T, dtype=dtype)

    duration = raw.shape[1] / fs if fs else 0.0
    if el_nums is not None and len(el_nums) == n_ch_total:
        sel_nums = np.asarray(el_nums, dtype=int).ravel()[ch_idx]
    else:
        sel_nums = np.arange(1, len(ch_idx) + 1)
    sel_names = (list(el_names) if el_names is not None
                 and len(el_names) == n_ch_total else None)
    if sel_names is not None:
        sel_names = [sel_names[i] for i in ch_idx]

    return Recording(
        fs=fs, n_channels=len(ch_idx), duration=duration,
        spikes=[np.array([]) for _ in ch_idx], raw=raw,
        el_nums=sel_nums, el_names=sel_names, kind=kind, path=path,
        t0=i0 / fs if fs else 0.0,
        full_duration=rec_dur if rec_dur else duration,
        fileinfo=str(fileinfo))


# -- TS --------------------------------------------------------------------

def _recording_from_spikes_struct(spikez, path, kind, h5=None):
    """Build a Recording from a SPIKEZ struct (v7 object or h5py group).

    ``SPIKEZ.TS`` is the (max_spikes x n_electrodes) second-based
    0-padded spike-time matrix of ``read_mat.m``; ``TS == 0`` selects
    the negative-spike set ``SPIKEZ.neg`` (read_mat.m:89-94).
    """
    import h5py  # noqa: F401  (isinstance checks below)
    def field(name, default=None):
        if h5 is not None:
            if name not in spikez:
                return default
            obj = spikez[name]
            # [()] only valid on datasets; groups are returned as-is
            return obj[()] if isinstance(obj, h5py.Dataset) else obj
        return getattr(spikez, name, default)

    def unwrap(v):
        while isinstance(v, np.ndarray) and v.dtype == object \
                and v.size == 1:
            v = v.flat[0]
        return v

    TS = np.asarray(unwrap(field("TS")))
    AMP = field("AMP", None)
    AMP = np.asarray(unwrap(AMP)) if AMP is not None else None

    if TS.size and not np.any(TS):
        # TS == 0: read_mat.m uses the negative-spike set instead
        neg = field("neg", None)
        if neg is not None:
            neg = unwrap(neg)
            if h5 is not None:
                TS = np.asarray(neg["TS"][()]) if "TS" in neg else TS
                AMP = (np.asarray(neg["AMP"][()])
                       if "AMP" in neg else AMP)
            else:
                TS = np.asarray(getattr(neg, "TS", TS))
                AMP = np.asarray(getattr(neg, "AMP", AMP))

    if TS.ndim != 2:
        raise ValueError(f"{path}: SPIKEZ.TS is not a 2-D matrix")

    # orientation: electrodes are columns (read_mat.m: nr_channel =
    # size(SPIKEZ.TS, 2)).  v7.3 files are stored transposed.
    pref = unwrap(field("PREF", None))
    n_ch = 0
    if h5 is not None and pref is not None:
        if isinstance(pref, h5py.Group):      # noqa: F821
            if "nr_channel" in pref:
                n_ch = int(_scalar(pref["nr_channel"][()]))
    elif pref is not None:
        n_ch = int(_get(pref, "nr_channel", 0) or 0)
    if not n_ch:
        n_field = field("N", None)
        if n_field is not None:
            n_field = np.asarray(unwrap(n_field)).ravel()
            n_ch = int(n_field.size)
    if not n_ch:
        n_ch = TS.shape[1]

    if TS.shape[1] != n_ch and TS.shape[0] == n_ch:
        TS = TS.T
        if AMP is not None and AMP.shape[0] == n_ch:
            AMP = AMP.T

    n_ch = TS.shape[1]
    fs = 0.0
    rec_dur = 0.0
    el_nums = None
    el_names = None
    if h5 is not None:
        if isinstance(pref, h5py.Group):      # noqa: F821
            if "SaRa" in pref:
                fs = _scalar(pref["SaRa"][()])
            if "rec_dur" in pref:
                rec_dur = _scalar(pref["rec_dur"][()])
            if "EL_NUMS" in pref:
                el_nums = np.asarray(pref["EL_NUMS"][()]).ravel()
            if "EL_NAMES" in pref:
                # stored like the RAW path's EL_NAMES (references into
                # #refs#, decoded by _h5_decode) — read_mat.m uses them
                # for the electrode labels of TS files as well.  (This
                # was missing: every v7.3 TS file silently showed the
                # EL_NUMS fallback, e.g. 'EL 57.0' on the real Lille
                # recording.)
                el_names = [_h5_decode(r, h5)
                            for r in np.asarray(
                                pref["EL_NAMES"][()]).ravel()]
                if not any(el_names):
                    el_names = None
    elif pref is not None:
        fs = _get(pref, "SaRa", 0.0)
        rec_dur = _get(pref, "rec_dur", 0.0)
        el_nums = _get(pref, "EL_NUMS", None)
        el_names = _get(pref, "EL_NAMES", None)

    if not fs or fs <= 0:
        fs = 10_000.0   # DrCell legacy default (read_mat.m T vector)
    if not rec_dur or rec_dur <= 0:
        rec_dur = float(np.nanmax(TS)) if TS.size and np.any(TS) else 0.0
        rec_dur = max(rec_dur, 1.0 / fs)

    spikes, amplitudes = [], []
    for ch in range(n_ch):
        col = TS[:, ch]
        valid = col[col > 0]                 # 0-padding (read_mat.m:140)
        valid = np.sort(valid)
        spikes.append(valid.astype(float))
        if AMP is not None and AMP.shape == TS.shape:
            amp = AMP[col > 0, ch].astype(float)
            # keep amplitude aligned with the sorted times
            order = np.argsort(col[col > 0])
            amplitudes.append(amp[order])
        else:
            amplitudes.append(np.ones(len(valid)))
    if el_names is None and el_nums is not None:
        # EL_NUMS arrives as float (MATLAB doubles) — format integral
        # values without the decimal point ("EL 12", not "EL 12.0")
        el_names = [f"EL {int(n)}" for n in np.asarray(el_nums).ravel()]

    return Recording(
        fs=fs, n_channels=n_ch, duration=rec_dur, spikes=spikes,
        amplitudes=amplitudes, raw=None, el_nums=el_nums,
        el_names=el_names, kind=kind, path=path, t0=0.0,
        full_duration=rec_dur)


def _get(struct, name, default=None):
    """Attribute access on a scipy mat_struct with scalar unpacking."""
    value = getattr(struct, name, default)
    if isinstance(value, np.ndarray) and value.size == 1:
        return value.item()
    return value


# ---------------------------------------------------------------------------
# Raw reconstruction from spikes (read_mat.m:183-196)
# ---------------------------------------------------------------------------

def reconstruct_raw_from_spikes(spikes, amplitudes, fs, duration):
    """Amplitude-stem "signal" of a TS file — port of read_mat.m:183-196.

    ``index = ceil(TS*SaRa)+1`` (MATLAB, 1-based) places each spike's
    amplitude into the raw matrix; 0-based this is sample
    ``ceil(t*fs)``.  Returns a ``(n_ch, n_samples)`` float32 matrix.
    """
    fs = float(fs) if fs else 10_000.0
    n_samples = int(round(float(duration) * fs))
    n_ch = len(spikes)
    raw = np.zeros((max(n_ch, 1), max(n_samples, 1)), dtype=np.float32)
    for ch, times in enumerate(spikes):
        if len(times) == 0:
            continue
        idx = np.ceil(np.asarray(times, dtype=float) * fs).astype(
            np.int64)
        keep = (idx >= 0) & (idx < n_samples)
        idx = idx[keep]
        amp = np.asarray(amplitudes[ch], dtype=float)[keep] \
            if len(amplitudes) > ch else np.ones(len(idx))
        raw[ch, idx] = amp
    return raw
