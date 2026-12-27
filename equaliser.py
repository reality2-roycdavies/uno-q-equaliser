"""Band definitions and starting curves for the UNO Q stereo equaliser."""

from typing import NamedTuple

MIN_DB = -12.0
MAX_DB = 6.0
STEP_DB = 0.5

SINK_NAME = "unoq_eq.input"
PLAYBACK_NAME = "unoq_eq.output"


class Band(NamedTuple):
    filter_type: str
    frequency_hz: int
    q: float


# In signal order. A shelf at 0 dB lets bypass flatten the sub band too.
BANDS = {
    "sub_cut": Band("bq_lowshelf", 45, 0.707),
    "bass_shelf": Band("bq_lowshelf", 90, 0.707),
    "low_mid": Band("bq_peaking", 250, 1.0),
    "mid": Band("bq_peaking", 1000, 1.0),
    "treble": Band("bq_highshelf", 6000, 0.707),
}


def _s300(*, sub_cut=0.0, bass_shelf=0.0, low_mid=0.0, mid=0.0, treble=0.0):
    """Include the S300 correction once, in the actual gains shown by the sliders."""
    return {
        "sub_cut": max(MIN_DB, sub_cut - 3.0),
        "bass_shelf": max(MIN_DB, bass_shelf - 4.0),
        "low_mid": low_mid,
        "mid": mid,
        "treble": treble,
    }


PRESETS = {
    "Flat": _s300(),
    "Late Night Bass Cut": _s300(sub_cut=-6.0, bass_shelf=-9.0, low_mid=-2.5),
    "Voice Clear": _s300(bass_shelf=-4.0, low_mid=-2.0, mid=2.0),
    "Rock": _s300(bass_shelf=1.5, low_mid=-1.5, mid=0.5, treble=2.0),
    "Pop": _s300(bass_shelf=1.0, low_mid=-1.0, mid=1.5, treble=1.0),
    "Jazz": _s300(sub_cut=-1.5, low_mid=1.0, treble=1.0),
    "Classical": _s300(bass_shelf=0.5, low_mid=-0.5, treble=0.5),
    "Acoustic": _s300(bass_shelf=-2.0, low_mid=-1.0, mid=1.0, treble=1.5),
    "Electronic": _s300(sub_cut=1.0, bass_shelf=1.0, low_mid=-2.0, treble=1.5),
    "Bass Boost": _s300(bass_shelf=2.5),
    "Treble Boost": _s300(treble=2.5),
}
