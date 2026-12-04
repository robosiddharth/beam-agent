"""BTIE Commercial Smart TV Brand, Series, and Model Catalog.

Maps consumer TV brand names, commercial model series, and marketing names
to underlying OS protocols and pairing mechanics so non-technical users
never have to figure out their TV operating system.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from tools.tv.types import TVBrand


@dataclass
class TVCatalogEntry:
    id: str
    brand_name: str
    display_title: str
    os_protocol: TVBrand
    os_display_name: str
    pairing_type: str  # 'pin', 'screen_prompt', 'instant'
    pairing_instructions: str
    default_port: int
    popular_models: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    badge_color: str = "blue"


# Comprehensive consumer catalog of major worldwide TV brands and product lines
SMART_TV_CATALOG: dict[str, TVCatalogEntry] = {
    # 1. Samsung
    "samsung": TVCatalogEntry(
        id="samsung",
        brand_name="Samsung",
        display_title="Samsung Smart TV (Tizen)",
        os_protocol=TVBrand.SAMSUNG_TIZEN,
        os_display_name="Samsung Tizen OS",
        pairing_type="screen_prompt",
        pairing_instructions="A pop-up notification will appear at the top of your TV. Select 'Allow' using your Samsung physical remote.",
        default_port=8002,
        popular_models=[
            "Neo QLED (QN900, QN800, QN90, QN85)",
            "OLED Series (S95D, S90D, S95C, S90C)",
            "The Frame / The Serif / The Sero (LS03B, LS01)",
            "Crystal UHD (CU8000, CU7000, AU8000)",
            "QLED 4K (Q80C, Q70C, Q60C, Q60B)",
        ],
        keywords=["samsung", "tizen", "the frame", "neo qled", "crystal uhd", "qled", "smart hub"],
        badge_color="blue",
    ),

    # 2. LG Electronics
    "lg": TVCatalogEntry(
        id="lg",
        brand_name="LG",
        display_title="LG Smart TV (webOS)",
        os_protocol=TVBrand.LG_WEBOS,
        os_display_name="LG webOS",
        pairing_type="screen_prompt",
        pairing_instructions="A prompt will appear: 'A device wants to connect to your TV'. Click 'Accept' with your LG Magic Remote.",
        default_port=3000,
        popular_models=[
            "LG OLED G-Series (G4, G3, G2 Gallery Edition)",
            "LG OLED C-Series (C4, C3, C2, C1, CX)",
            "LG OLED B-Series (B4, B3, B2)",
            "LG QNED Mini-LED (QNED90, QNED85, QNED80)",
            "LG NanoCell 4K (Nano75, Nano80)",
            "LG UHD 4K (UR9000, UQ8000)",
        ],
        keywords=["lg", "webos", "oled", "qned", "nanocell", "magic remote", "thinq"],
        badge_color="red",
    ),

    # 3. Sony
    "sony": TVCatalogEntry(
        id="sony",
        brand_name="Sony",
        display_title="Sony Bravia (Google TV / Android TV)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV / Android TV",
        pairing_type="pin",
        pairing_instructions="A 6-character code will appear on your Sony screen. Enter it here in Beam to complete pairing.",
        default_port=6467,
        popular_models=[
            "Sony Bravia XR Master Series (A95L, Z9K, A90K)",
            "Sony Bravia 9 / 8 / 7 (2024 flagship lineup)",
            "Sony Bravia XR OLED (A80L, A80K, A80J)",
            "Sony Bravia XR Full Array LED (X90L, X90K, X95L)",
            "Sony Bravia 4K LED (X85L, X80L, X77L)",
        ],
        keywords=["sony", "bravia", "xr", "triluminos", "cognitive processor"],
        badge_color="green",
    ),

    # 4. TCL (Google TV variants - primary modern line)
    "tcl_google": TVCatalogEntry(
        id="tcl_google",
        brand_name="TCL",
        display_title="TCL Smart TV (Google TV)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV",
        pairing_type="pin",
        pairing_instructions="A 6-character code will appear on your TV screen. Enter it here in Beam.",
        default_port=6467,
        popular_models=[
            "TCL QM8 / QM7 Mini-LED (Flagship)",
            "TCL Q7 / Q6 QLED 4K",
            "TCL 6-Series (R646, R655 Google TV Edition)",
            "TCL 5-Series / 4-Series (S546, S446 Google TV)",
            "TCL C-Series (C845, C745, C645 Global Lineup)",
        ],
        keywords=["tcl", "tcl google tv", "qm8", "qm7", "c845", "c745"],
        badge_color="green",
    ),

    # 5. TCL (Roku TV variants)
    "tcl_roku": TVCatalogEntry(
        id="tcl_roku",
        brand_name="TCL",
        display_title="TCL Roku TV",
        os_protocol=TVBrand.ROKU,
        os_display_name="Roku OS",
        pairing_type="instant",
        pairing_instructions="Connects instantly over your local Wi-Fi. Ensure 'Settings → System → Advanced → Control by mobile apps' is enabled on your Roku.",
        default_port=8060,
        popular_models=[
            "TCL 6-Series Roku TV (R635, R625)",
            "TCL 5-Series Roku TV (S535)",
            "TCL 4-Series Roku TV (S435, S425)",
            "TCL 3-Series HD Roku TV",
        ],
        keywords=["tcl roku", "tcl roku tv", "r635", "s535", "s435"],
        badge_color="purple",
    ),

    # 6. Hisense (Google TV variants)
    "hisense_google": TVCatalogEntry(
        id="hisense_google",
        brand_name="Hisense",
        display_title="Hisense Smart TV (Google TV)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV",
        pairing_type="pin",
        pairing_instructions="A 6-character code will appear on your Hisense screen. Enter it in Beam.",
        default_port=6467,
        popular_models=[
            "Hisense U8 Series Mini-LED (U8N, U8K, U8H)",
            "Hisense U7 Series Gaming 144Hz (U7N, U7K, U7H)",
            "Hisense U6 Series QLED (U6N, U6K, U6H)",
            "Hisense A6 Series 4K UHD (A6N, A6K, A6H)",
            "Hisense UX 85-inch Ultra-flagship",
        ],
        keywords=["hisense", "hisense google tv", "u8k", "u7k", "u6k", "u8n", "uled"],
        badge_color="green",
    ),

    # 7. Hisense (Roku TV variants)
    "hisense_roku": TVCatalogEntry(
        id="hisense_roku",
        brand_name="Hisense",
        display_title="Hisense Roku TV",
        os_protocol=TVBrand.ROKU,
        os_display_name="Roku OS",
        pairing_type="instant",
        pairing_instructions="Connects instantly without pairing codes over your home network.",
        default_port=8060,
        popular_models=[
            "Hisense R8 Series Roku TV",
            "Hisense R6 Series 4K Roku TV (R6E, R6G)",
            "Hisense H4 Series HD Roku TV",
        ],
        keywords=["hisense roku", "hisense roku tv", "r6e", "r6g"],
        badge_color="purple",
    ),

    # 8. Roku Branded TVs & Players
    "roku": TVCatalogEntry(
        id="roku",
        brand_name="Roku",
        display_title="Roku TV / Streaming Stick / Ultra",
        os_protocol=TVBrand.ROKU,
        os_display_name="Roku OS",
        pairing_type="instant",
        pairing_instructions="Connects instantly over your local network. No PIN code required.",
        default_port=8060,
        popular_models=[
            "Roku Plus Series 4K QLED TV",
            "Roku Select Series 4K Smart TV",
            "Roku Ultra / Ultra LT Streaming Player",
            "Roku Streaming Stick 4K / 4K+",
            "Roku Express 4K+ / Express",
        ],
        keywords=["roku", "roku tv", "roku ultra", "streaming stick", "roku express"],
        badge_color="purple",
    ),

    # 9. Vizio
    "vizio": TVCatalogEntry(
        id="vizio",
        brand_name="Vizio",
        display_title="Vizio SmartCast / VIZIO OS",
        os_protocol=TVBrand.VIZIO,
        os_display_name="VIZIO OS (SmartCast)",
        pairing_type="pin",
        pairing_instructions="A 4-digit PIN will appear on your Vizio screen. Enter it in Beam.",
        default_port=7345,
        popular_models=[
            "Vizio Quantum Pro 4K QLED",
            "Vizio OLED Series",
            "Vizio M-Series Quantum (M6, M7)",
            "Vizio V-Series 4K UHD",
            "Vizio D-Series Full HD",
        ],
        keywords=["vizio", "smartcast", "vizio os", "m-series", "v-series", "d-series"],
        badge_color="amber",
    ),

    # 10. Xiaomi / Mi
    "xiaomi": TVCatalogEntry(
        id="xiaomi",
        brand_name="Xiaomi",
        display_title="Xiaomi Smart TV / Mi Box (Google TV / PatchWall)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV / Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN shown on your Xiaomi screen.",
        default_port=6467,
        popular_models=[
            "Xiaomi TV S Pro Mini LED (85/75/65)",
            "Xiaomi TV Q2 4K QLED",
            "Xiaomi Smart TV X Pro / X Series 4K",
            "Mi TV 4A / 4S / 5X Horizon Edition",
            "Xiaomi TV Box S (2nd Gen) / Mi TV Stick 4K",
        ],
        keywords=["xiaomi", "mi tv", "redmi tv", "patchwall", "mi box"],
        badge_color="green",
    ),

    # 11. OnePlus
    "oneplus": TVCatalogEntry(
        id="oneplus",
        brand_name="OnePlus",
        display_title="OnePlus TV (Android TV / OxygenPlay)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN shown on your OnePlus TV screen.",
        default_port=6467,
        popular_models=[
            "OnePlus TV Q1 / Q1 Pro 4K QLED",
            "OnePlus TV U1S Series (65, 55, 50)",
            "OnePlus TV Y1S Pro 4K / Y1S Edge",
        ],
        keywords=["oneplus", "oneplus tv", "oxygenplay", "q1 pro", "u1s", "y1s"],
        badge_color="green",
    ),

    # 12. Philips (Google TV / Android TV line)
    "philips": TVCatalogEntry(
        id="philips",
        brand_name="Philips",
        display_title="Philips Smart TV (Google TV / Android TV / Ambilight)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV / Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN shown on your Philips Ambilight screen.",
        default_port=6467,
        popular_models=[
            "Philips OLED+ 908 / 907 Ambilight (Flagship)",
            "Philips OLED 808 / 807 Series",
            "Philips The One (PUS8808 / PUS8507 Performance)",
            "Philips The Xtra Mini-LED (PML9008)",
        ],
        keywords=["philips", "ambilight", "philips oled", "the one"],
        badge_color="green",
    ),

    # 13. Google / Chromecast / Streamer
    "google": TVCatalogEntry(
        id="google",
        brand_name="Google",
        display_title="Google TV Streamer / Chromecast with Google TV",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN shown on your Google TV screen.",
        default_port=6467,
        popular_models=[
            "Google TV Streamer 4K (2024)",
            "Chromecast with Google TV (4K)",
            "Chromecast with Google TV (HD)",
        ],
        keywords=["chromecast", "google tv", "google tv streamer", "google cast"],
        badge_color="green",
    ),

    # 14. NVIDIA Shield TV
    "nvidia": TVCatalogEntry(
        id="nvidia",
        brand_name="NVIDIA",
        display_title="NVIDIA Shield TV / Shield Pro (Android TV)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN displayed on your Shield TV.",
        default_port=6467,
        popular_models=[
            "NVIDIA Shield TV Pro (4K HDR)",
            "NVIDIA Shield TV (Compact Tube)",
        ],
        keywords=["nvidia", "shield", "shield tv", "shield pro", "tegra"],
        badge_color="green",
    ),

    # 15. Sharp (Android/Google TV & Roku TV)
    "sharp": TVCatalogEntry(
        id="sharp",
        brand_name="Sharp",
        display_title="Sharp Aquos (Google TV / Android TV)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV / Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN displayed on your Sharp screen.",
        default_port=6467,
        popular_models=[
            "Sharp Aquos XLED Mini LED (FV1X, GP1X)",
            "Sharp Aquos 4K Google TV (FN, FK Series)",
            "Sharp Aquos Roku TV Lineup",
        ],
        keywords=["sharp", "aquos", "xled"],
        badge_color="green",
    ),

    # 16. Toshiba (Google TV & Fire TV editions)
    "toshiba": TVCatalogEntry(
        id="toshiba",
        brand_name="Toshiba",
        display_title="Toshiba Smart TV (Google TV / Fire Edition)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV / Android TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN displayed on your Toshiba screen.",
        default_port=6467,
        popular_models=[
            "Toshiba M550 Quantum Series",
            "Toshiba C350 Series 4K UHD",
            "Toshiba Fire TV Edition (V35, C350KU)",
        ],
        keywords=["toshiba", "regza", "m550", "c350"],
        badge_color="green",
    ),

    # 17. Insignia (Roku TV & Fire TV)
    "insignia": TVCatalogEntry(
        id="insignia",
        brand_name="Insignia",
        display_title="Insignia Roku TV",
        os_protocol=TVBrand.ROKU,
        os_display_name="Roku OS",
        pairing_type="instant",
        pairing_instructions="Connects instantly without entering pairing codes.",
        default_port=8060,
        popular_models=[
            "Insignia F50 QLED Series",
            "Insignia F30 Series 4K UHD",
            "Insignia F20 Series 1080p Smart TV",
        ],
        keywords=["insignia", "insignia roku", "f30", "f50"],
        badge_color="purple",
    ),

    # 18. Panasonic (Modern Google TV & Pro models)
    "panasonic": TVCatalogEntry(
        id="panasonic",
        brand_name="Panasonic",
        display_title="Panasonic Smart TV (Google TV / Master OLED)",
        os_protocol=TVBrand.ANDROID_TV,
        os_display_name="Google TV",
        pairing_type="pin",
        pairing_instructions="Enter the 6-character PIN displayed on your Panasonic screen.",
        default_port=6467,
        popular_models=[
            "Panasonic Z95A / Z90A Master OLED (2024)",
            "Panasonic MZ2000 / MZ1500 Pro OLED",
            "Panasonic MX950 Mini-LED / MX800 Google TV",
        ],
        keywords=["panasonic", "viera", "master oled", "mz2000", "z95a"],
        badge_color="green",
    ),
}


def lookup_tv_by_model_or_brand(query: str) -> Optional[TVCatalogEntry]:
    """Fuzzy resolves any consumer TV brand, model series, or query into a catalog entry.
    
    Examples:
        - "Sony Bravia XR" -> Sony (Android TV)
        - "LG OLED C3" -> LG (webOS)
        - "The Frame" -> Samsung (Tizen)
        - "TCL 6-Series" -> TCL Google TV
        - "TCL Roku" -> TCL Roku
        - "Hisense U8K" -> Hisense Google TV
        - "Shield TV" -> Nvidia Shield
        - "Mi TV 4X" -> Xiaomi
        - "Chromecast" -> Google
    """
    clean = query.strip().lower()

    # Exact catalog id match
    if clean in SMART_TV_CATALOG:
        return SMART_TV_CATALOG[clean]

    # 1. Bounded brand name match in query (e.g. "lg", "sony", "samsung", "tcl", "hisense", "vizio")
    words = set(re.findall(r"[a-z0-9]+", clean))
    for entry in SMART_TV_CATALOG.values():
        brand_lower = entry.brand_name.lower()
        if brand_lower in words:
            # Check sub-variants (e.g. Roku vs Google for TCL or Hisense)
            if "roku" in words:
                if entry.os_protocol == TVBrand.ROKU:
                    return entry
                continue
            if "google" in words or "android" in words:
                if entry.os_protocol == TVBrand.ANDROID_TV:
                    return entry
                continue
            return entry

    # 2. Check specific distinctive multi-word or single-word keywords with word boundaries
    for entry in SMART_TV_CATALOG.values():
        for kw in entry.keywords:
            kw_clean = kw.strip().lower()
            pattern = r"\b" + re.escape(kw_clean) + r"\b"
            if re.search(pattern, clean):
                return entry

    # 3. Model series token matching (skip common stopwords like 'the', 'box', 'oled', 'series', '4k', etc.)
    stopwords = {
        "the", "a", "an", "and", "or", "in", "of", "for", "with",
        "oled", "series", "4k", "8k", "uhd", "smart", "tv", "tvs",
        "edition", "lineup", "full", "array", "led", "mini", "box", "stick",
        "pro", "plus", "max", "ultra", "hd", "hub"
    }
    for entry in SMART_TV_CATALOG.values():
        for model in entry.popular_models:
            tokens = re.findall(r"[a-z0-9]+", model.lower())
            for token in tokens:
                if len(token) >= 2 and token not in stopwords and token in words:
                    return entry

    return None


def get_all_catalog_entries() -> list[TVCatalogEntry]:
    """Returns the ordered full catalog of worldwide TV brands."""
    return list(SMART_TV_CATALOG.values())
