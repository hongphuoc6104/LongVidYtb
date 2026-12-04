"""Multi-channel registry (SSOT for the 8-niche TikTok + YouTube experiment).

Each ``ChannelProfile`` bundles niche, persona, script tone, hook formulas, short/long
format specs, a Flow visual identity and researched reference channels. Production
reuses the existing pipeline unchanged (architect -> scriptwriting -> Flow CDP ->
Colab TTS -> Remotion render); a channel only swaps *content* inputs: ``brief.style``,
``brief.tone``, cast appearance and the ``brief.channel_profile`` provenance stamp.

Long-form YouTube videos feed short TikTok videos through the existing
``spinoff_shorts`` / ``omni_platform`` path (``sys/omni_platform.py``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

REGISTRY_VERSION = 1
CHANNEL_STYLE_PREFIX = "ch_"


@dataclass(frozen=True)
class FormatSpec:
    """Duration and retention structure for one output format."""

    format_profile: str
    duration_seconds: Tuple[int, int]
    beat_interval_seconds: Tuple[float, float]
    structure: Tuple[str, ...]
    closing: str


@dataclass(frozen=True)
class VisualIdentity:
    """Flow prompt identity. ``style_description`` is written verbatim into ``brief.style``."""

    profile_id: str
    label: str
    style_description: str
    cast_appearance: str
    outfit: str
    palette: Tuple[str, ...]
    thumbnail_rule: str


@dataclass(frozen=True)
class ReferenceChannel:
    name: str
    platform: str
    format: str  # "short" | "long"
    learn: str


@dataclass(frozen=True)
class SpeedOptimizationSpec:
    """Per-channel speed optimization & hybrid Remotion/Flow production profile."""

    render_mode: str  # "flow_full_frame" | "hybrid_motion" | "screen_capture_hybrid"
    fast_short_max_images: int
    spinoff_shorts_per_long: int
    remotion_motion_ratio: float
    estimated_short_minutes: Tuple[int, int]
    estimated_bundle_minutes: Tuple[int, int]
    notes: str


DEFAULT_BANNED_CTA_PHRASES: Tuple[str, ...] = (
    "đừng quên like",
    "nhấn chuông",
    "bấm chuông",
    "like share",
    "like và share",
    "like, share",
    "subscribe",
    "đăng ký kênh",
    "ấn theo dõi ngay",
    "bấm theo dõi ngay",
    "hãy like",
    "nhớ like",
    "để ủng hộ kênh",
)

ENGLISH_BANNED_CTA_PHRASES: Tuple[str, ...] = (
    "don't forget to like",
    "hit the bell",
    "smash that like",
    "like and subscribe",
    "subscribe to the channel",
    "leave a like",
    "please subscribe",
)

ALL_BANNED_CTA_PHRASES: Tuple[str, ...] = DEFAULT_BANNED_CTA_PHRASES + ENGLISH_BANNED_CTA_PHRASES

CHANNEL_ALIASES: Dict[str, str] = {}

CHANNEL_DESCRIPTIONS: Dict[str, str] = {
    "su_ke_lai": (
        "Tái hiện lịch sử Việt Nam và thế giới qua lăng kính điện ảnh kịch tính, chân thực "
        "và giàu cảm xúc. Mỗi tập phim là một câu chuyện lịch sử sống động, chính xác, "
        "giúp người xem thấu hiểu sâu sắc cội nguồn và thời đại."
    ),
}


@dataclass(frozen=True)
class EngagementSpec:
    """Channel persona engagement, bridge to long-form, and closing CTA contracts."""

    cta_voice: str
    bridge_templates: Tuple[str, ...]
    close_templates: Tuple[str, ...]
    endcard_text: str
    banned_cta_phrases: Tuple[str, ...] = DEFAULT_BANNED_CTA_PHRASES


@dataclass(frozen=True)
class ChannelProfile:
    id: str
    name: str
    niche: str
    promise: str
    audience: str
    persona: str
    tone: str
    tone_rules: Tuple[str, ...]
    hook_formulas: Tuple[str, ...]
    avoid: Tuple[str, ...]
    short_spec: FormatSpec
    long_spec: FormatSpec
    visual: VisualIdentity
    references: Tuple[ReferenceChannel, ...]
    seed_topics: Tuple[str, ...]
    hashtags: Tuple[str, ...]
    monetization: Tuple[str, ...]
    philosophy_id: str = "cognition"
    voice: str = "VietNarrator"
    speed: float = 1.0
    wave: int = 1
    language: str = "vi"
    speed_optimization: Optional[SpeedOptimizationSpec] = None
    engagement: Optional[EngagementSpec] = None
    extra: Mapping[str, Any] = field(default_factory=dict)
    description: str = ""

    def __post_init__(self) -> None:
        if not self.description:
            desc = CHANNEL_DESCRIPTIONS.get(self.id) or CHANNEL_DESCRIPTIONS.get(CHANNEL_ALIASES.get(self.id, ""), "")
            if desc:
                object.__setattr__(self, "description", desc)

    @property
    def slug(self) -> str:
        return self.id.replace("_", "-")

    @property
    def git_branch(self) -> str:
        return f"channel/{self.slug}"

    @property
    def workspace_dirname(self) -> str:
        return f"channel-{self.slug}"

    @property
    def platform_routing(self) -> Dict[str, str]:
        return {"tiktok": "short_9x16", "youtube": "long_16x9"}

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, default=list)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def spec_for(self, format_profile: str) -> FormatSpec:
        if format_profile == self.short_spec.format_profile:
            return self.short_spec
        if format_profile == self.long_spec.format_profile:
            return self.long_spec
        raise ValueError(f"Channel '{self.id}' has no spec for format '{format_profile}'")


def _short(duration: Tuple[int, int], closing: str, structure: Tuple[str, ...] | None = None) -> FormatSpec:
    return FormatSpec(
        format_profile="short_9x16",
        duration_seconds=duration,
        beat_interval_seconds=(2.0, 5.0),
        structure=structure
        or (
            "Hook <= 3s: shocking claim or relatable pain + striking first frame",
            "Open loop: promise the answer, delay it",
            "Escalation beats every 2-5s (new visual, number or twist)",
            "Payoff: answer the loop in one clear image",
            "Closing line",
        ),
        closing=closing,
    )


def _long(duration: Tuple[int, int], closing: str, structure: Tuple[str, ...] | None = None) -> FormatSpec:
    return FormatSpec(
        format_profile="long_16x9",
        duration_seconds=duration,
        beat_interval_seconds=(20.0, 30.0),
        structure=structure
        or (
            "Cold open 0-30s: strongest scene of the video, no channel intro",
            "Stakes: why this matters to the viewer's own life",
            "3-5 chapters, each opens with a mini-hook and ends with a re-hook",
            "Pattern interrupt every 20-30s (story, number, visual gag)",
            "Synthesis + practical takeaway",
            "Closing line pointing to the next video",
        ),
        closing=closing,
    )


def _build_channels() -> Tuple[ChannelProfile, ...]:
    return (
        ChannelProfile(
            id="su_ke_lai",
            name="Sử Kể Lại",
            niche="Lịch sử Việt Nam và thế giới kể như phim",
            promise="Lịch sử không khô: mỗi tập là một bộ phim ngắn có nhân vật và kịch tính.",
            audience="Người trẻ 16-35 yêu lịch sử nhưng sợ sách giáo khoa",
            persona="Người kể chuyện trầm, biết nghỉ đúng lúc, thỉnh thoảng chêm câu hài",
            tone="Kể chuyện điện ảnh, kịch tính, tôn trọng sự thật lịch sử",
            tone_rules=(
                "Start in the middle of the decisive moment, then rewind.",
                "Every episode centers on one person and one choice.",
                "Separate documented facts from legend explicitly ('tương truyền...').",
                "Use recurring light gags sparingly; never mock national heroes.",
            ),
            hook_formulas=(
                "Năm [năm], một [nhân vật] chỉ có [nguồn lực nhỏ] đối đầu [đối thủ lớn].",
                "Quyết định này của [nhân vật] đã thay đổi lịch sử Việt Nam.",
                "Sự thật đằng sau [sự kiện quen thuộc] không giống sách giáo khoa.",
                "Chỉ một sai lầm, cả [triều đại/đội quân] sụp đổ.",
            ),
            avoid=("Politically sensitive modern history", "Unverified legends presented as fact", "Graphic violence"),
            short_spec=_short((60, 90), "Cắt ở cao trào: 'Phần tiếp theo có trên YouTube'."),
            long_spec=_long((900, 1500), "Gợi tập tiếp theo của series.",
                            ("Cold open in the decisive moment",
                             "Rewind: who, where, what was at stake",
                             "Rising action in 3-4 acts with cliffhanger re-hooks",
                             "Climax and consequence",
                             "Legacy: what it means for Vietnam today",
                             "Next episode tease")),
            visual=VisualIdentity(
                profile_id="ch_dong_ho_folk",
                label="Tranh dân gian Đông Hồ / khắc gỗ trên giấy dó",
                style_description=(
                    "2D Vietnamese Dong Ho folk woodblock-print illustration: bold carved black woodcut outlines "
                    "(#1E1E1E), flat natural-pigment fills in vermilion (#B5332E), pagoda-tree yellow (#D9A520), "
                    "indigo (#2C4A6E) and leaf green (#5E7D3A) on a warm handmade do-paper canvas (#EFE4C8) with a "
                    "subtle paper fiber texture; stylized flat folk figures in period costume, symmetrical "
                    "decorative composition, orthographic 2D, no gradients, no photorealism, no 3D."
                ),
                cast_appearance=(
                    "Stylized Dong Ho folk-print human figures with round faces, simple almond eyes, rosy cheek dots and "
                    "period-accurate Vietnamese costume for the episode's era"
                ),
                outfit="Era-specific flat costume in vermilion, indigo or yellow pigment, woodcut line folds only",
                palette=("#EFE4C8", "#B5332E", "#D9A520", "#2C4A6E", "#5E7D3A", "#1E1E1E"),
                thumbnail_rule="One hero figure in action pose + 2-4 word title carved in woodcut letters on do paper.",
            ),
            references=(
                ReferenceChannel("Sử Lược - Tóm Tắt Lịch Sử", "TikTok/YouTube", "short",
                                 "Fast map-driven summaries with narrative pacing."),
                ReferenceChannel("OverSimplified", "YouTube", "long",
                                 "History as a multi-episode sitcom with recurring gags (format only)."),
                ReferenceChannel("Hồn Sử Việt", "YouTube", "long",
                                 "Illustrated storytelling of Vietnamese legends and heroes."),
            ),
            seed_topics=(
                "Trận Bạch Đằng 938: cái bẫy cọc gỗ của Ngô Quyền",
                "Vì sao Lý Công Uẩn dời đô về Thăng Long",
                "Nguyễn Huệ hành quân thần tốc 1789",
                "Trạng Quỳnh: thật hay chỉ là truyền thuyết",
                "Vì sao chữ Quốc ngữ thay thế chữ Nôm",
            ),
            hashtags=("#lichsu", "#lichsuvietnam", "#sukelai", "#kechuyen", "#learnontiktok"),
            monetization=("YouTube AdSense (watch time dài)", "Affiliate sách lịch sử", "Series membership"),
            wave=1,
            speed_optimization=SpeedOptimizationSpec(
                render_mode="flow_full_frame",
                fast_short_max_images=8,
                spinoff_shorts_per_long=4,
                remotion_motion_ratio=0.25,
                estimated_short_minutes=(10, 14),
                estimated_bundle_minutes=(40, 50),
                notes="Invest full Dong Ho artwork into YouTube Long, then extract 4 cliffhanger TikTok Shorts via omni_platform (0 extra images).",
            ),
            engagement=EngagementSpec(
                cta_voice="Người kể trầm",
                bridge_templates=(
                    "Nước cờ cuối của Ngô Quyền, bản đầy đủ có trên YouTube Sử Kể Lại.",
                ),
                close_templates=(
                    "Nếu thấy đáng nhớ, ở lại nghe tiếp những trận sau.",
                ),
                endcard_text="BẢN ĐẦY ĐỦ TRÊN YOUTUBE",
                banned_cta_phrases=DEFAULT_BANNED_CTA_PHRASES,
            ),
        ),
    )


_CHANNELS: Optional[Dict[str, ChannelProfile]] = None


def channels() -> Dict[str, ChannelProfile]:
    """Return all channel profiles keyed by id (lazy, so visual_style loads once)."""
    global _CHANNELS
    if _CHANNELS is None:
        _CHANNELS = {c.id: c for c in _build_channels()}
    return _CHANNELS


def channel_ids() -> List[str]:
    return list(channels())


def get_channel(channel_id: str) -> ChannelProfile:
    key = (channel_id or "").strip()
    norm_key = key.replace("-", "_")
    resolved_key = CHANNEL_ALIASES.get(key, CHANNEL_ALIASES.get(norm_key, norm_key))
    found = channels().get(resolved_key) or channels().get(key)
    if found is None:
        raise ValueError(f"Unknown channel '{key}'. Allowed: {sorted(channels())}")
    return found


def get_channel_description(channel_id: str) -> str:
    """Return rich, niche-specific, SEO-optimized description (150-350 chars) for a channel."""
    key = (channel_id or "").strip()
    norm_key = key.replace("-", "_")
    resolved_key = CHANNEL_ALIASES.get(key, CHANNEL_ALIASES.get(norm_key, norm_key))
    if resolved_key in CHANNEL_DESCRIPTIONS:
        return CHANNEL_DESCRIPTIONS[resolved_key]
    try:
        ch = get_channel(key)
        return ch.description or CHANNEL_DESCRIPTIONS.get(ch.id, "")
    except Exception:
        return CHANNEL_DESCRIPTIONS.get(key, "")


def channel_for_style(style: Optional[str]) -> Optional[ChannelProfile]:
    """Find the channel whose non-default visual identity owns ``style`` verbatim."""
    if not style:
        return None
    for ch in channels().values():
        if ch.visual.profile_id.startswith(CHANNEL_STYLE_PREFIX) and ch.visual.style_description == style:
            return ch
    return None


ARCHETYPE_MAP: Dict[str, Dict[str, str]] = {
    "su_ke_lai": {"id": "woodcut_gouache", "label": "10. Woodblock Print & Night Gouache"},
}


def get_visual_archetype(channel_id: str) -> Dict[str, str]:
    """Return canonical 10-Archetype ID and badge label for a channel."""
    key = (channel_id or "").strip()
    norm_key = key.replace("-", "_")
    resolved_key = CHANNEL_ALIASES.get(key, CHANNEL_ALIASES.get(norm_key, norm_key))
    return dict(ARCHETYPE_MAP.get(resolved_key, ARCHETYPE_MAP.get(key, {"id": "unknown", "label": "Unknown Archetype"})))


def channel_profile_stamp(channel_id: str) -> Dict[str, Any]:
    """Provenance stamp matching ``brief-v3.json#/properties/channel_profile``."""
    ch = get_channel(channel_id)
    return {"id": ch.id, "version": REGISTRY_VERSION, "sha256": ch.sha256}


def channel_cast(channel_id: str, character_id: str = "CH01") -> Dict[str, str]:
    """Primary cast entry for ``content.characters`` using the channel's visual identity."""
    ch = get_channel(channel_id)
    return {
        "id": character_id,
        "name": ch.persona,
        "appearance": f"{ch.visual.cast_appearance}. {ch.visual.outfit}.",
        "outfit": ch.visual.outfit,
    }


def apply_channel(brief: Mapping[str, Any], channel_id: str) -> Dict[str, Any]:
    """Return a copy of ``brief`` with channel content inputs applied.

    Only schema-valid brief-v3 fields are touched: ``style``, ``tone``,
    ``channel_profile`` and the voice/speed of each output. Format, duration and
    every production contract stay owned by the existing pipeline.
    """
    ch = get_channel(channel_id)
    out = dict(brief)
    out["style"] = ch.visual.style_description
    out["tone"] = ch.tone
    out["channel_profile"] = channel_profile_stamp(ch.id)
    outputs = [dict(o) for o in out.get("outputs") or []]
    for o in outputs:
        o.setdefault("voice", ch.voice)
        o.setdefault("speed", ch.speed)
    if outputs:
        out["outputs"] = outputs
    tags = [t.lstrip("#") for t in ch.hashtags]
    kws = list(out.get("seo_keywords") or [])
    out["seo_keywords"] = kws + [t for t in tags if t not in kws]
    if ch.engagement is not None:
        eng = asdict(ch.engagement)
        out["engagement"] = {
            k: list(v) if isinstance(v, (list, tuple)) else v
            for k, v in eng.items()
        }
    return out


def writer_brief(channel_id: str, format_profile: str) -> str:
    """Markdown guidance handed to vp-research-architect / vp-scriptwriting for one job."""
    ch = get_channel(channel_id)
    spec = ch.spec_for(format_profile)
    lines = [
        f"# Channel: {ch.name} ({ch.id}) — {format_profile}",
        f"Promise: {ch.promise}",
        f"Audience: {ch.audience}",
        f"Persona: {ch.persona}",
        f"Tone: {ch.tone}",
        f"Duration: {spec.duration_seconds[0]}-{spec.duration_seconds[1]}s; "
        f"new beat every {spec.beat_interval_seconds[0]:g}-{spec.beat_interval_seconds[1]:g}s",
        "## Structure",
        *[f"- {s}" for s in spec.structure],
        f"- Closing: {spec.closing}",
        "## Tone rules",
        *[f"- {r}" for r in ch.tone_rules],
        "## Hook formulas",
        *[f"- {h}" for h in ch.hook_formulas],
        "## Avoid",
        *[f"- {a}" for a in ch.avoid],
        f"## Visual: {ch.visual.label}",
        f"- Thumbnail: {ch.visual.thumbnail_rule}",
    ]
    if ch.speed_optimization is not None:
        so = ch.speed_optimization
        lines.extend(
            [
                "## Speed & Hybrid Render Optimization",
                f"- Git branch: `{ch.git_branch}` | Local workspace: `{ch.workspace_dirname}`",
                f"- Platform routing: TikTok = `{ch.platform_routing['tiktok']}`, YouTube = `{ch.platform_routing['youtube']}`",
                f"- Render mode: `{so.render_mode}` (Remotion motion ratio: {int(so.remotion_motion_ratio * 100)}%)",
                f"- Fast-short max Flow images: {so.fast_short_max_images} | Spin-off shorts per YouTube long: {so.spinoff_shorts_per_long}",
                f"- Target build time: {so.estimated_short_minutes[0]}-{so.estimated_short_minutes[1]} min/short, "
                f"{so.estimated_bundle_minutes[0]}-{so.estimated_bundle_minutes[1]} min/bundle",
                f"- Strategy: {so.notes}",
            ]
        )
    return "\n".join(lines)


# ==============================================================================
# Non-Destructive Competitor Rebuild Bridge (V3.3)
# ==============================================================================

REBUILT_CHANNEL_ALIASES: Dict[str, str] = {}


def _resolve_rebuilt_channel_keys(channel_id: str) -> Tuple[str, str, str]:
    """Resolve (lang, formula_key, norm_id) for the active VN channel."""
    raw = (channel_id or "").strip().lower()
    aliased = REBUILT_CHANNEL_ALIASES.get(raw, raw)
    u = aliased.replace("-", "_")

    from channels.vn_flow_video_formulas import VN_FLOW_VIDEO_FORMULAS

    if u in VN_FLOW_VIDEO_FORMULAS:
        return "VN", u, u

    if raw in CHANNEL_ALIASES:
        leg_aliased = CHANNEL_ALIASES[raw]
        leg_u = leg_aliased.replace("-", "_")
        if leg_u in VN_FLOW_VIDEO_FORMULAS:
            return "VN", leg_u, leg_u

    raise ValueError(f"Unknown rebuilt channel '{channel_id}'. Expected 'su_ke_lai'.")


def get_rebuilt_competitor_formula(channel_id: str) -> Dict[str, Any]:
    """Return the merged Flow physics + 5-stage dialogue formula dict for a VN channel."""
    _lang, key, _norm_id = _resolve_rebuilt_channel_keys(channel_id)
    from channels.vn_competitor_script_formulas import VN_COMPETITOR_SCRIPT_FORMULAS
    from channels.vn_flow_video_formulas import VN_FLOW_VIDEO_FORMULAS

    flow_data = dict(VN_FLOW_VIDEO_FORMULAS[key])
    script_data = VN_COMPETITOR_SCRIPT_FORMULAS.get(key, {})
    merged = dict(flow_data)
    for k, v in script_data.items():
        if k not in merged or k in ("competitor_dialogue_formula", "competitor_name", "voice"):
            merged[k] = v
    return merged


def get_rebuilt_visual_identity(channel_id: str) -> VisualIdentity:
    """Return a VisualIdentity populated with the rebuilt competitor benchmark.

    Resolves both VN channels (via VN_FLOW_VIDEO_FORMULAS) and EN channels + 4 renamed EN aliases
    (via EN_FLOW_VIDEO_FORMULAS), with profile_id=f"ch_rebuilt_{norm_id}".
    """
    _lang, _key, norm_id = _resolve_rebuilt_channel_keys(channel_id)
    formula = get_rebuilt_competitor_formula(channel_id)

    # Resolve legacy channel profile if available for fallback appearance/palette
    try:
        legacy_ch = get_channel(channel_id)
    except Exception:
        legacy_ch = None

    profile_id = f"ch_rebuilt_{norm_id}"
    label = (
        formula.get("new_visual_label")
        or formula.get("competitor_benchmark")
        or formula.get("competitor_name")
        or (legacy_ch.visual.label if legacy_ch else f"Rebuilt {norm_id}")
    )
    style_description = (
        formula.get("style_description")
        or formula.get("continuity_anchor")
        or (legacy_ch.visual.style_description if legacy_ch else "")
    )
    thumbnail_rule = (
        formula.get("thumbnail_rule")
        or (legacy_ch.visual.thumbnail_rule if legacy_ch else "")
        or f"One high-contrast focal subject representing {formula.get('competitor_benchmark', norm_id)}, 2-4 uppercase bold words, zero overlay card, 25% margin"
    )
    cast_appearance = (
        formula.get("cast_appearance")
        or (legacy_ch.visual.cast_appearance if legacy_ch else "Realistic documentary subject with contextual focus")
    )
    outfit = (
        formula.get("outfit")
        or (legacy_ch.visual.outfit if legacy_ch else "Contextual documentary styling, zero cartoon elements")
    )
    palette = (
        tuple(formula.get("palette", ()))
        or (legacy_ch.visual.palette if legacy_ch else ("#0F172A", "#38BDF8", "#F59E0B", "#10B981"))
    )

    return VisualIdentity(
        profile_id=profile_id,
        label=label,
        style_description=style_description,
        cast_appearance=cast_appearance,
        outfit=outfit,
        palette=palette,
        thumbnail_rule=thumbnail_rule,
    )


def apply_rebuilt_channel(brief: Mapping[str, Any], channel_id: str) -> Dict[str, Any]:
    """Apply rebuilt competitor visual identity and formulas to brief.

    Calls apply_channel(brief, channel_id), overrides out["style"] with rebuilt
    competitor style_description, and attaches out["rebuilt_competitor_benchmark"].
    """
    out = apply_channel(brief, channel_id)
    rebuilt_visual = get_rebuilt_visual_identity(channel_id)
    formula = get_rebuilt_competitor_formula(channel_id)

    out["style"] = rebuilt_visual.style_description
    benchmark = (
        formula.get("competitor_benchmark")
        or formula.get("competitor_name")
        or ""
    )
    out["rebuilt_competitor_benchmark"] = benchmark
    out["rebuilt_visual_label"] = rebuilt_visual.label
    out["rebuilt_profile_id"] = rebuilt_visual.profile_id

    formula_voice = formula.get("voice")
    if formula_voice and "outputs" in out:
        for o in out["outputs"]:
            o["voice"] = formula_voice

    return out

