"""BTIE Content Resolver for zero D-pad deep linking across streaming platforms."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from tools.tv.types import TVBrand


@dataclass
class ResolvedContent:
    platform: str
    app_id: str
    content_uri: str
    search_query: str = ""
    title_id: str = ""
    extra_payload: Dict[str, str] = None

    def __post_init__(self):
        if self.extra_payload is None:
            self.extra_payload = {}


class ContentResolver:
    """Translates user requests (e.g. 'Stranger Things on Netflix') into brand-specific deep links."""

    # Brand-specific App IDs for major streaming platforms
    APP_IDS: Dict[str, Dict[TVBrand, str]] = {
        "netflix": {
            TVBrand.ANDROID_TV: "com.netflix.ninja",
            TVBrand.LG_WEBOS: "netflix",
            TVBrand.SAMSUNG_TIZEN: "3201907018807",
            TVBrand.ROKU: "12",
            TVBrand.VIZIO: "netflix",
        },
        "youtube": {
            TVBrand.ANDROID_TV: "com.google.android.youtube.tv",
            TVBrand.LG_WEBOS: "youtube.leanback.v4",
            TVBrand.SAMSUNG_TIZEN: "111299001912",
            TVBrand.ROKU: "837",
            TVBrand.VIZIO: "youtube",
        },
        "spotify": {
            TVBrand.ANDROID_TV: "com.spotify.tv.android",
            TVBrand.LG_WEBOS: "spotify",
            TVBrand.SAMSUNG_TIZEN: "3201606009684",
            TVBrand.ROKU: "22271",
            TVBrand.VIZIO: "spotify",
        },
        "prime": {
            TVBrand.ANDROID_TV: "com.amazon.amazonvideo.livingroom",
            TVBrand.LG_WEBOS: "amazon",
            TVBrand.SAMSUNG_TIZEN: "3201512006785",
            TVBrand.ROKU: "13",
            TVBrand.VIZIO: "amazonvideo",
        },
        "disney": {
            TVBrand.ANDROID_TV: "com.disney.disneyplus",
            TVBrand.LG_WEBOS: "com.disney.disneyplus-prod",
            TVBrand.SAMSUNG_TIZEN: "3201901017640",
            TVBrand.ROKU: "291097",
            TVBrand.VIZIO: "disneyplus",
        },
        "max": {
            TVBrand.ANDROID_TV: "com.wbd.stream",
            TVBrand.LG_WEBOS: "com.wbd.stream",
            TVBrand.SAMSUNG_TIZEN: "3202303030310",
            TVBrand.ROKU: "61322",
            TVBrand.VIZIO: "max",
        },
        "twitch": {
            TVBrand.ANDROID_TV: "tv.twitch.android.app",
            TVBrand.LG_WEBOS: "twitch",
            TVBrand.SAMSUNG_TIZEN: "3201806016432",
            TVBrand.ROKU: "10224",
            TVBrand.VIZIO: "twitch",
        },
        "appletv": {
            TVBrand.ANDROID_TV: "com.apple.atve.androidtv.appletv",
            TVBrand.LG_WEBOS: "com.apple.appletv",
            TVBrand.SAMSUNG_TIZEN: "3201807016597",
            TVBrand.ROKU: "551012",
            TVBrand.VIZIO: "appletv",
        },
    }

    KNOWN_POPULAR_TITLES: Dict[str, Tuple[str, str]] = {
        # title -> (platform, title_id)
        "stranger things": ("netflix", "80057281"),
        "dune": ("max", "dune-part-two"),
        "dune 2": ("max", "dune-part-two"),
        "dune part two": ("max", "dune-part-two"),
        "interstellar": ("prime", "B00TU9UFTS"),
        "inception": ("netflix", "70131314"),
        "the witcher": ("netflix", "80189685"),
        "squid game": ("netflix", "81040344"),
        "breaking bad": ("netflix", "70143836"),
        "the mandalorian": ("disney", "the-mandalorian"),
        "rick and morty": ("max", "rick-and-morty"),
    }

    def normalize_platform(self, name: str) -> str:
        q = name.strip().lower()
        if "netflix" in q:
            return "netflix"
        if "youtube" in q:
            return "youtube"
        if "spotify" in q:
            return "spotify"
        if "prime" in q or "amazon" in q:
            return "prime"
        if "disney" in q:
            return "disney"
        if "max" in q or "hbo" in q:
            return "max"
        if "twitch" in q:
            return "twitch"
        if "apple" in q or "atv" in q:
            return "appletv"
        return q

    def resolve(
        self,
        query: str,
        platform_hint: Optional[str] = None,
        brand: TVBrand = TVBrand.ANDROID_TV,
        is_search: bool = False,
    ) -> ResolvedContent:
        """Resolves query and target brand into an actionable ResolvedContent."""
        clean_query = query.strip()
        platform = self.normalize_platform(platform_hint or "")

        # Check if query mentions a platform explicitly (e.g. "lofi beats on youtube")
        for plat_key in self.APP_IDS.keys():
            pattern = rf"\b(?:on|in|from|via)\s+{plat_key}\b"
            if re.search(pattern, clean_query, re.IGNORECASE):
                platform = plat_key
                clean_query = re.sub(pattern, "", clean_query, flags=re.IGNORECASE).strip()
                break

        # Detect platform from URL domains if present
        lower_raw = clean_query.lower()
        if "youtube.com" in lower_raw or "youtu.be" in lower_raw:
            platform = "youtube"
        elif "netflix.com" in lower_raw:
            platform = "netflix"
        elif "spotify.com" in lower_raw:
            platform = "spotify"

        if not platform:
            # Default to YouTube for music/search, Netflix for movies/shows
            if any(term in clean_query.lower() for term in ["music", "song", "video", "lofi", "beats", "trailer", "news"]):
                platform = "youtube"
            else:
                platform = "netflix"

        app_id = self.APP_IDS.get(platform, {}).get(brand, platform)

        # Extract YouTube Video ID if present (e.g. dQw4w9WgXcQ or https://youtube.com/watch?v=...)
        yt_match = re.search(r"(?:v=|youtu\.be/|embed/)([a-zA-Z0-9_-]{11})", clean_query)
        if yt_match:
            video_id = yt_match.group(1)
            return self._format_youtube_video(video_id, "youtube", self.APP_IDS.get("youtube", {}).get(brand, "youtube"), brand)

        # Check if URL directly passed
        if clean_query.startswith("http://") or clean_query.startswith("https://"):
            return self._format_direct_url(clean_query, platform, app_id, brand)

        # Check known titles (unless explicit search mode requested)
        lower_q = clean_query.lower()
        if not is_search and lower_q in self.KNOWN_POPULAR_TITLES:
            known_plat, title_id = self.KNOWN_POPULAR_TITLES[lower_q]
            if not platform_hint:
                platform = known_plat
                app_id = self.APP_IDS.get(platform, {}).get(brand, platform)
            return self._format_title(title_id, clean_query, platform, app_id, brand)

        # Fallback to in-app search deep-link
        return self._format_search(clean_query, platform, app_id, brand)

    def _format_direct_url(self, url: str, platform: str, app_id: str, brand: TVBrand) -> ResolvedContent:
        return ResolvedContent(
            platform=platform,
            app_id=app_id,
            content_uri=url,
        )

    def _format_title(self, title_id: str, query: str, platform: str, app_id: str, brand: TVBrand) -> ResolvedContent:
        if platform == "netflix":
            if brand == TVBrand.ANDROID_TV:
                uri = f"https://www.netflix.com/title/{title_id}"
            elif brand == TVBrand.LG_WEBOS:
                uri = f"m=https://www.netflix.com/title/{title_id}"
            elif brand == TVBrand.SAMSUNG_TIZEN:
                uri = f"https://www.netflix.com/title/{title_id}"
            elif brand == TVBrand.ROKU:
                uri = f"contentId={title_id}&mediaType=series"
            else:
                uri = f"https://www.netflix.com/title/{title_id}"
            return ResolvedContent(platform=platform, app_id=app_id, content_uri=uri, title_id=title_id)

        # Default URL
        return ResolvedContent(
            platform=platform,
            app_id=app_id,
            content_uri=f"https://www.{platform}.com/title/{title_id}",
            title_id=title_id,
        )

    def _format_youtube_video(self, video_id: str, platform: str, app_id: str, brand: TVBrand) -> ResolvedContent:
        if brand == TVBrand.ANDROID_TV:
            uri = f"https://www.youtube.com/watch?v={video_id}"
        elif brand == TVBrand.LG_WEBOS or brand == TVBrand.SAMSUNG_TIZEN:
            uri = f"v={video_id}"
        elif brand == TVBrand.ROKU:
            uri = f"contentId={video_id}&mediaType=live"
        else:
            uri = f"https://www.youtube.com/watch?v={video_id}"

        return ResolvedContent(
            platform="youtube",
            app_id=app_id,
            content_uri=uri,
            title_id=video_id,
        )

    def _format_search(self, query: str, platform: str, app_id: str, brand: TVBrand) -> ResolvedContent:
        encoded = urllib.parse.quote_plus(query)

        if platform == "youtube":
            uri = f"https://www.youtube.com/results?search_query={encoded}"
        elif platform == "netflix":
            uri = f"nflx://www.netflix.com/search?q={encoded}"
        elif platform == "spotify":
            uri = f"spotify:search:{encoded}"
        else:
            uri = f"https://www.{platform}.com/search?q={encoded}"

        return ResolvedContent(
            platform=platform,
            app_id=app_id,
            content_uri=uri,
            search_query=query,
        )
