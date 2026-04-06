"""Vocabulary library for restoration timelapse content generation."""

from __future__ import annotations

from typing import Any


class RestorationVocabulary:
    """Vocabulary and creative options for restoration timelapse videos."""

    CANONICAL_SUBNICHES = {
        "restorasi:renovasi-rumah",
        "restorasi:restorasi-mobil",
        "restorasi:restorasi-objek-kecil",
    }

    SUBNICHE_ALIASES = {
        "renovasi-rumah": "restorasi:renovasi-rumah",
        "renovasi_rumah": "restorasi:renovasi-rumah",
        "home-renovation": "restorasi:renovasi-rumah",
        "restorasi-mobil": "restorasi:restorasi-mobil",
        "restorasi_mobil": "restorasi:restorasi-mobil",
        "car-restoration": "restorasi:restorasi-mobil",
        "restorasi-objek-kecil": "restorasi:restorasi-objek-kecil",
        "restorasi_objek_kecil": "restorasi:restorasi-objek-kecil",
        "small-object-restoration": "restorasi:restorasi-objek-kecil",
    }

    SUBJECTS = {
        "restorasi:renovasi-rumah": [
            "dapur tua",
            "kamar mandi vintage",
            "ruang tamu klasik",
            "teras rumah",
            "garasi",
            "ruang keluarga",
            "kamar tidur",
        ],
        "restorasi:restorasi-mobil": [
            "mobil klasik tahun 70-an",
            "VW Beetle tua",
            "sedan vintage",
            "truk pickup klasik",
            "mobil sport retro",
            "mobil keluarga jadul",
        ],
        "restorasi:restorasi-objek-kecil": [
            "sepatu kulit vintage",
            "jam tangan antik",
            "kamera film lama",
            "radio transistor",
            "mesin ketik klasik",
            "sepeda lipat tua",
            "tas kulit usang",
        ],
    }

    MATERIALS = {
        "restorasi:renovasi-rumah": [
            "keramik",
            "kayu jati",
            "beton",
            "cat dinding",
            "granit",
            "marmer",
        ],
        "restorasi:restorasi-mobil": [
            "bodi logam",
            "cat mobil",
            "krom",
            "interior kulit",
            "dashboard plastik",
            "mesin",
        ],
        "restorasi:restorasi-objek-kecil": [
            "kulit",
            "logam",
            "plastik",
            "kaca",
            "kain",
            "kayu",
        ],
    }

    DAMAGE_PROFILES = {
        "restorasi:renovasi-rumah": [
            "retak dan kusam",
            "cat mengelupas",
            "keramik pecah",
            "kayu lapuk",
            "jamur dan noda",
        ],
        "restorasi:restorasi-mobil": [
            "karat parah",
            "cat pudar dan mengelupas",
            "interior robek",
            "krom berkarat",
            "mesin macet",
        ],
        "restorasi:restorasi-objek-kecil": [
            "kulit retak dan kering",
            "logam berkarat",
            "plastik kusam",
            "kaca buram",
            "jahitan lepas",
        ],
    }

    CONDITION_START_TEMPLATES = [
        "sangat rusak dan terabaikan",
        "kondisi buruk dengan kerusakan parah",
        "terbengkalai dan tidak terawat",
        "rusak berat memerlukan restorasi total",
    ]

    FINISH_STATE_TEMPLATES = [
        "seperti baru kembali",
        "dipulihkan sempurna",
        "kondisi prima seperti aslinya",
        "transformasi total menjadi sempurna",
    ]

    ACTIONS = {
        "discovery": [
            "inspeksi awal",
            "dokumentasi kerusakan",
            "penilaian kondisi",
            "pengukuran area",
        ],
        "deep_cleaning": [
            "pembersihan menyeluruh",
            "penghilangan kotoran",
            "pencucian detail",
            "pengamplasan permukaan",
        ],
        "repair_or_rebuild": [
            "perbaikan struktur",
            "penggantian bagian rusak",
            "pengelasan",
            "pemasangan ulang",
            "rekonstruksi",
        ],
        "refinement_or_polish": [
            "pengecatan",
            "pemolesan",
            "finishing detail",
            "pelapisan pelindung",
        ],
        "final_reveal": [
            "hasil akhir",
            "transformasi lengkap",
            "before-after comparison",
            "detail finishing",
        ],
    }

    AUDIO_CUES = {
        "discovery": [
            "ambient workshop sounds",
            "footsteps and inspection noises",
            "camera shutter clicks",
            "measuring tape sounds",
        ],
        "deep_cleaning": [
            "scrubbing and brushing sounds",
            "water spray and rinse",
            "sanding and grinding",
            "vacuum and air compressor",
        ],
        "repair_or_rebuild": [
            "power tool sounds",
            "hammering and drilling",
            "welding sparks",
            "mechanical assembly clicks",
        ],
        "refinement_or_polish": [
            "spray paint hiss",
            "polishing buffer hum",
            "brush strokes",
            "coating application sounds",
        ],
        "final_reveal": [
            "dramatic music swell",
            "satisfying completion sounds",
            "ambient showcase atmosphere",
            "subtle celebration tones",
        ],
    }

    REVEAL_STYLES = [
        "slow camera pan revealing transformation",
        "side-by-side before-after split screen",
        "rotating turntable showcase",
        "dramatic lighting reveal",
        "close-up detail sweep",
    ]

    @classmethod
    def normalize_subniche(cls, subniche: str) -> str:
        """Normalize subniche key to canonical form."""
        normalized = subniche.lower().strip()
        if normalized in cls.CANONICAL_SUBNICHES:
            return normalized
        return cls.SUBNICHE_ALIASES.get(normalized, normalized)

    @classmethod
    def get_subjects(cls, subniche: str) -> list[str]:
        """Get subject options for a subniche."""
        canonical = cls.normalize_subniche(subniche)
        return cls.SUBJECTS.get(canonical, [])

    @classmethod
    def get_materials(cls, subniche: str) -> list[str]:
        """Get material options for a subniche."""
        canonical = cls.normalize_subniche(subniche)
        return cls.MATERIALS.get(canonical, [])

    @classmethod
    def get_damage_profiles(cls, subniche: str) -> list[str]:
        """Get damage profile options for a subniche."""
        canonical = cls.normalize_subniche(subniche)
        return cls.DAMAGE_PROFILES.get(canonical, [])

    @classmethod
    def get_actions(cls, phase: str) -> list[str]:
        """Get action options for a phase."""
        return cls.ACTIONS.get(phase, [])

    @classmethod
    def get_audio_cues(cls, phase: str) -> list[str]:
        """Get audio cue options for a phase."""
        return cls.AUDIO_CUES.get(phase, [])
