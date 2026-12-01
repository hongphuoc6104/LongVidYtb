"""Subtle Organic CTA & Channel-Soul Rotation Engine for Video Pilot.

Provides warm, charming, natural Vietnamese CTAs tailored for:
  - `su_ke_lai` (*Sử Kể Lại*)
  - `ban_do_quyen_luc` (*Bản Đồ Quyền Lực*)
  - Generic `{channel_name}` channels

Enforces:
  - 5 alternating engagement categories (`SAVE_BOOKMARK`, `SEND_TO_FRIEND`,
    `WARM_APPRECIATION`, `THOUGHTFUL_COMMENT`, `CHANNEL_COMPANION`)
  - Zero adjacent category repeats
  - `min_gap >= 36` consecutive videos per `(channel_id, format_profile)` backed
    by gitignored `sys/runs/cta_rotation_ledger.json`
  - Format syllable budgets (`short_9x16`: bridge <= 22, close <= 24,
    bridge + close <= 38; `long_16x9`: mid_cta 14-22 syl, close 16-24 syl)
  - Zero banned pushy CTA phrases, zero "video đến đây là hết", zero digits/%/raw acronyms in tts_text.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SYS_DIR = Path(__file__).resolve().parents[1]
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))

from tools.cta_tone_linter import (  # noqa: E402
    DEFAULT_BANNED_CTA_PHRASES,
    MAX_BRIDGE_SYLLABLES,
    MAX_CLOSE_SYLLABLES,
    MAX_SHORT_OUTRO_SYLLABLES,
    _find_phrase_insensitive,
    count_syllables_whitespace,
    lint_cta,
)
from tools.vn_text_normalizer import detect_unnormalized_tokens  # noqa: E402

CTA_CATEGORIES: Tuple[str, ...] = (
    "SAVE_BOOKMARK",
    "SEND_TO_FRIEND",
    "WARM_APPRECIATION",
    "THOUGHTFUL_COMMENT",
    "CHANNEL_COMPANION",
)

DEFAULT_MIN_GAP = 36
DEFAULT_LEDGER_PATH = SYS_DIR / "runs" / "cta_rotation_ledger.json"

CHANNEL_NAME_MAP: Dict[str, str] = {
    "su_ke_lai": "Sử Kể Lại",
    "ban_do_quyen_luc": "Bản Đồ Quyền Lực",
}

EXTRA_BANNED_CTA_PHRASES: Tuple[str, ...] = (
    "video đến đây là hết",
    "clip đến đây là hết",
    "hãy nhấn",
    "nhớ đăng ký",
    "đừng quên đăng ký",
)

LONG_MID_MIN_SYLLABLES = 14
LONG_MID_MAX_SYLLABLES = 22
LONG_CLOSE_MIN_SYLLABLES = 16
LONG_CLOSE_MAX_SYLLABLES = 24


@dataclass(frozen=True)
class LongCloseVariant:
    """Immutable Long 16:9 closing CTA variant (16-24 syllables, before lingering hook)."""

    variant_id: str
    category: str
    channel_scope: str
    close: str


@dataclass(frozen=True)
class LongMidVariant:
    """Immutable Long 16:9 mid-video Peak-Aha CTA variant (14-22 syllables, 38-44% window)."""

    variant_id: str
    category: str
    channel_scope: str
    mid_cta: str


@dataclass(frozen=True)
class ShortPairVariant:
    """Immutable Short 9:16 (bridge, close) outro CTA pair (final 12-15%, <= 38 syllables)."""

    variant_id: str
    category: str
    channel_scope: str
    bridge: str
    close: str


# ---------------------------------------------------------------------------
# LONG 16:9 CLOSE VARIANTS (70 total: 15 su_ke_lai + 15 ban_do_quyen_luc + 40 generic)
# Every single variant is 16-24 whitespace syllables, zero digits/acronyms.
# ---------------------------------------------------------------------------
LONG_CLOSE_VARIANTS: Tuple[LongCloseVariant, ...] = (
    # --- su_ke_lai (15: 3 per category) ---
    LongCloseVariant(
        "LC_SKL_01",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Nếu thấy mạch sử hôm nay đáng nhớ, bạn hãy cất lại để tối nào thảnh thơi nghe tiếp.",
    ),
    LongCloseVariant(
        "LC_SKL_02",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Bạn có thể lưu lại hồ sơ này bên Sử Kể Lại, để khi cần tra chiếu lại thật nhanh.",
    ),
    LongCloseVariant(
        "LC_SKL_03",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Những chi tiết sử cũ dễ trôi qua nhanh, nên bạn cứ giữ lại tập này cho riêng mình.",
    ),
    LongCloseVariant(
        "LC_SKL_04",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Nếu quanh bạn có ai mê đọc sử cũ, gửi nhẹ câu chuyện này để tối nay cùng hàn huyên.",
    ),
    LongCloseVariant(
        "LC_SKL_05",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Bạn hãy chuyển tập sử này, cho người bạn vẫn hay tranh luận cùng mình chuyện tiền nhân xưa.",
    ),
    LongCloseVariant(
        "LC_SKL_06",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Có khi một người quen của bạn cũng đang tìm góc nhìn sử này, gửi cho họ xem cùng nhé.",
    ),
    LongCloseVariant(
        "LC_SKL_07",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Cảm ơn bạn đã ngồi lại bên trang sử hôm nay, dành trọn mười mấy phút bình tâm suy ngẫm.",
    ),
    LongCloseVariant(
        "LC_SKL_08",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Rất quý khoảng lặng bạn vừa dành, để đi hết từng mảnh ký ức cùng Sử Kể Lại tối nay.",
    ),
    LongCloseVariant(
        "LC_SKL_09",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Cảm ơn bạn đã lắng nghe chậm rãi, giữ cho những trang sử xưa luôn ấm hơi thở hôm nay.",
    ),
    LongCloseVariant(
        "LC_SKL_10",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Đặt mình vào thế cuộc năm ấy, bạn nghĩ quyết định nào đã xoay chuyển cả vận mệnh về sau?",
    ),
    LongCloseVariant(
        "LC_SKL_11",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Nếu được hỏi lại sử cũ một điều còn bỏ ngỏ, bạn muốn gửi câu hỏi nào dưới phần bình luận?",
    ),
    LongCloseVariant(
        "LC_SKL_12",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Chi tiết nào trong hồ sơ vừa rồi khiến bạn chững lại lâu nhất, viết xuống để ta bàn tiếp nhé.",
    ),
    LongCloseVariant(
        "LC_SKL_13",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Góc bàn trà của Sử Kể Lại vẫn luôn sáng đèn, chờ bạn ở những trang hồ sơ kỳ sau.",
    ),
    LongCloseVariant(
        "LC_SKL_14",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Chúng ta sẽ còn mở tiếp nhiều mảnh ghép sử Việt, ít người chạm tới trên Sử Kể Lại.",
    ),
    LongCloseVariant(
        "LC_SKL_15",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Mong bạn vẫn giữ thói quen ghé Sử Kể Lại mỗi tối, để cùng đọc lại chuyện cha ông xưa.",
    ),

    # --- ban_do_quyen_luc (15: 3 per category) ---
    LongCloseVariant(
        "LC_BQL_01",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Bạn có thể giữ lại hồ sơ địa lý này, để lúc tin nóng nổ ra còn đối chiếu lại.",
    ),
    LongCloseVariant(
        "LC_BQL_02",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Những con số nút thắt thế giới đổi rất nhanh, lưu tập này lại để khi cần mở ra xem.",
    ),
    LongCloseVariant(
        "LC_BQL_03",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Hãy cất gọn tấm bản đồ phân tích vừa rồi, vào danh sách riêng để tiện xem lại sau này.",
    ),
    LongCloseVariant(
        "LC_BQL_04",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Nếu có người bạn hay theo dõi kinh tế thế giới, gửi nhẹ tập này cho họ cùng đọc vị nhé.",
    ),
    LongCloseVariant(
        "LC_BQL_05",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Bạn thử chuyển hồ sơ này, cho người đồng nghiệp hay hỏi vì sao chuỗi cung ứng lại đắt đỏ.",
    ),
    LongCloseVariant(
        "LC_BQL_06",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Một tấm bản đồ sáng tỏ luôn đáng đọc cùng bạn bè, gửi cho người hợp gu bên cạnh bạn nhé.",
    ),
    LongCloseVariant(
        "LC_BQL_07",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Cảm ơn bạn đã đi trọn từng lớp bản đồ hôm nay, giữ cái nhìn điềm tĩnh giữa dòng tin nhiễu.",
    ),
    LongCloseVariant(
        "LC_BQL_08",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Rất trân trọng thời gian bạn dành cùng Bản Đồ Quyền Lực, để bóc tách từng mắt xích phức tạp.",
    ),
    LongCloseVariant(
        "LC_BQL_09",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Cảm ơn bạn đã kiên nhẫn lần theo những đường dây ngầm, ít xuất hiện trên mặt báo thường ngày.",
    ),
    LongCloseVariant(
        "LC_BQL_10",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Nhìn từ bàn cờ vừa rồi, theo bạn mắt xích nào dễ rạn nứt sớm nhất trong vài năm tới?",
    ),
    LongCloseVariant(
        "LC_BQL_11",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Nếu đặt mình vào vị thế nước nhỏ, bạn chọn phương án dự phòng nào, để lại góc nhìn bên dưới.",
    ),
    LongCloseVariant(
        "LC_BQL_12",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Dữ kiện nào trong tập hôm nay khiến bạn bất ngờ nhất, chia sẻ ngắn gọn dưới phần bình luận nhé.",
    ),
    LongCloseVariant(
        "LC_BQL_13",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Bản Đồ Quyền Lực sẽ tiếp tục lần theo, những điểm nghẽn thầm lặng định hình thế giới quanh ta.",
    ),
    LongCloseVariant(
        "LC_BQL_14",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Mong được tiếp tục đồng hành cùng bạn mỗi tối, trên Bản Đồ Quyền Lực qua nhiều hồ sơ mới.",
    ),
    LongCloseVariant(
        "LC_BQL_15",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Mạch phân tích của Bản Đồ Quyền Lực vẫn còn nối dài, sang những vùng đất chiến lược tiếp theo.",
    ),

    # --- generic (40: 8 per category, using {channel_name}) ---
    LongCloseVariant(
        "LC_GEN_01",
        "SAVE_BOOKMARK",
        "generic",
        "Nếu thấy góc nhìn này hữu ích, bạn cứ lưu lại tập này để hôm nào cần thì mở nghe.",
    ),
    LongCloseVariant(
        "LC_GEN_02",
        "SAVE_BOOKMARK",
        "generic",
        "Bạn có thể cất lại câu chuyện hôm nay, vào danh sách riêng để cuối tuần xem lại thật kỹ.",
    ),
    LongCloseVariant(
        "LC_GEN_03",
        "SAVE_BOOKMARK",
        "generic",
        "Giữ lại video này bên {channel_name}, sẽ giúp bạn nhớ nhanh cốt lõi khi câu chuyện lặp lại.",
    ),
    LongCloseVariant(
        "LC_GEN_04",
        "SAVE_BOOKMARK",
        "generic",
        "Một lần nghe đôi khi chưa hết ý, bạn cứ đánh dấu lại để lúc yên tĩnh ngẫm thêm nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_05",
        "SAVE_BOOKMARK",
        "generic",
        "Hãy lưu nhẹ tập này lại, nếu bạn muốn giữ bên mình một tài liệu đối chiếu đáng tin cậy.",
    ),
    LongCloseVariant(
        "LC_GEN_06",
        "SAVE_BOOKMARK",
        "generic",
        "Bạn có thể giữ lại phần phân tích này, để chia sẻ hoặc tự xem lại khi cần nhắc nhớ.",
    ),
    LongCloseVariant(
        "LC_GEN_07",
        "SAVE_BOOKMARK",
        "generic",
        "Nếu phần giải mã vừa rồi chạm đúng điều bạn tìm, cứ cất gọn lại để xem khi rảnh.",
    ),
    LongCloseVariant(
        "LC_GEN_08",
        "SAVE_BOOKMARK",
        "generic",
        "Đừng để câu chuyện trôi mất giữa dòng tin, bạn hãy lưu lại tập này cho buổi tối khác.",
    ),
    LongCloseVariant(
        "LC_GEN_09",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu nhớ ngay tới một người bạn hợp câu chuyện này, gửi nhẹ tập này cho họ cùng xem nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_10",
        "SEND_TO_FRIEND",
        "generic",
        "Bạn thử chuyển video này, cho người hay cùng mình trò chuyện thâu đêm về những chủ đề sâu.",
    ),
    LongCloseVariant(
        "LC_GEN_11",
        "SEND_TO_FRIEND",
        "generic",
        "Một câu chuyện hay luôn tròn vị hơn khi có người bàn cùng, gửi cho bạn thân của bạn nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_12",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu quanh bạn có ai đang tò mò đúng nút thắt này, gửi cho họ xem chung cho vui.",
    ),
    LongCloseVariant(
        "LC_GEN_13",
        "SEND_TO_FRIEND",
        "generic",
        "Biết đâu một người quen của bạn đang cần đúng góc nhìn từ {channel_name}, gửi nhẹ cho họ nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_14",
        "SEND_TO_FRIEND",
        "generic",
        "Hãy chuyền tay câu chuyện vừa rồi, tới một người bạn mà bạn tin họ sẽ nghe đến giây cuối.",
    ),
    LongCloseVariant(
        "LC_GEN_15",
        "SEND_TO_FRIEND",
        "generic",
        "Bạn có thể gửi tập này cho người thân, như một gợi ý nhỏ cho cuộc trò chuyện cuối ngày.",
    ),
    LongCloseVariant(
        "LC_GEN_16",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu thấy chi tiết này đáng suy ngẫm, chuyển nhẹ sang cho một người bạn đồng điệu cùng đọc.",
    ),
    LongCloseVariant(
        "LC_GEN_17",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn đã nán lại đến cuối buổi trò chuyện hôm nay, giữa nhịp sống vội vã ngoài kia.",
    ),
    LongCloseVariant(
        "LC_GEN_18",
        "WARM_APPRECIATION",
        "generic",
        "Rất cảm ơn bạn đã dành sự tập trung trọn vẹn, để lắng nghe từng chi tiết cùng {channel_name}.",
    ),
    LongCloseVariant(
        "LC_GEN_19",
        "WARM_APPRECIATION",
        "generic",
        "Sự hiện diện điềm tĩnh của bạn, chính là lý do {channel_name} luôn giữ trọn nhịp kể chậm rãi.",
    ),
    LongCloseVariant(
        "LC_GEN_20",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn đã chọn dừng lại nghe hết câu chuyện dài, thay vì lướt qua những mảnh tin rời.",
    ),
    LongCloseVariant(
        "LC_GEN_21",
        "WARM_APPRECIATION",
        "generic",
        "Trân trọng từng phút bạn đồng hành cùng {channel_name}, để tìm hiểu tận gốc mọi cơ chế.",
    ),
    LongCloseVariant(
        "LC_GEN_22",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn đã tin tưởng dành khoảng thời gian quý giá buổi tối, cho câu chuyện của chúng ta.",
    ),
    LongCloseVariant(
        "LC_GEN_23",
        "WARM_APPRECIATION",
        "generic",
        "Thật vui vì hôm nay {channel_name} lại được cùng bạn, gỡ từng nút thắt một cách thảnh thơi.",
    ),
    LongCloseVariant(
        "LC_GEN_24",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn vì đã luôn lắng nghe, bằng sự tò mò tỉnh táo và tấm lòng cởi mở nhất.",
    ),
    LongCloseVariant(
        "LC_GEN_25",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Mảnh ghép nào trong câu chuyện vừa rồi khiến bạn băn khoăn nhất, để lại vài dòng bên dưới nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_26",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Bạn nhìn nhận thế nào về điểm ngoặt cuối cùng ấy, hãy góp một góc nhìn dưới phần bình luận.",
    ),
    LongCloseVariant(
        "LC_GEN_27",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Nếu được bổ sung thêm một chi tiết từ góc độ của bạn, bạn sẽ viết điều gì bên dưới?",
    ),
    LongCloseVariant(
        "LC_GEN_28",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Hãy để lại một câu hỏi hoặc nhận xét ngắn của bạn, để cuộc trao đổi dưới đây thêm sáng.",
    ),
    LongCloseVariant(
        "LC_GEN_29",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Bạn đồng tình hay còn điểm nào chưa thuyết phục, cứ chia sẻ thẳng thắn ngay bên dưới nhé.",
    ),
    LongCloseVariant(
        "LC_GEN_30",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Điều gì khiến bạn thay đổi suy nghĩ nhiều nhất sau tập này, kể lại cho mọi người cùng nghe.",
    ),
    LongCloseVariant(
        "LC_GEN_31",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Góc nhìn đa chiều luôn giúp bức tranh rõ nét hơn, rất mong đọc được suy nghĩ của bạn bên dưới.",
    ),
    LongCloseVariant(
        "LC_GEN_32",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Theo cảm nhận riêng của bạn, bài học lớn nhất đọng lại sau hồ sơ hôm nay là gì?",
    ),
    LongCloseVariant(
        "LC_GEN_33",
        "CHANNEL_COMPANION",
        "generic",
        "Chặng đường khám phá của {channel_name}, vẫn còn nhiều câu chuyện sâu lắng chờ bạn ở tập sau.",
    ),
    LongCloseVariant(
        "LC_GEN_34",
        "CHANNEL_COMPANION",
        "generic",
        "Nếu hợp nhịp kể chuyện này, mời bạn tiếp tục đồng hành cùng {channel_name} trong nhiều buổi tối tới.",
    ),
    LongCloseVariant(
        "LC_GEN_35",
        "CHANNEL_COMPANION",
        "generic",
        "Ngọn đèn nhỏ của {channel_name} vẫn luôn mở sẵn, chờ bạn quay lại ở những hồ sơ kế tiếp.",
    ),
    LongCloseVariant(
        "LC_GEN_36",
        "CHANNEL_COMPANION",
        "generic",
        "Hẹn gặp lại bạn giữa những câu chuyện tử tế, và sáng rõ hơn nữa trên kênh {channel_name}.",
    ),
    LongCloseVariant(
        "LC_GEN_37",
        "CHANNEL_COMPANION",
        "generic",
        "Hãy giữ nhịp kết nối nhẹ nhàng này, để mỗi tuần ta lại mở cùng nhau một chủ đề mới.",
    ),
    LongCloseVariant(
        "LC_GEN_38",
        "CHANNEL_COMPANION",
        "generic",
        "Cánh cửa của {channel_name} luôn rộng mở chào đón bạn trở lại, mỗi khi muốn tìm câu trả lời sâu.",
    ),
    LongCloseVariant(
        "LC_GEN_39",
        "CHANNEL_COMPANION",
        "generic",
        "Chúng mình sẽ còn gặp lại nhau rất sớm, qua những góc nhìn ít ai để ý trên {channel_name}.",
    ),
    LongCloseVariant(
        "LC_GEN_40",
        "CHANNEL_COMPANION",
        "generic",
        "Giữ một góc nhỏ cho {channel_name} trong thói quen cuối ngày của bạn, ta sẽ đi đường dài.",
    ),
)

# ---------------------------------------------------------------------------
# LONG 16:9 MID_CTA VARIANTS (46 total: 10 su_ke_lai + 10 ban_do_quyen_luc + 26 generic)
# Every single variant is 14-22 whitespace syllables, placed in 38-44% Peak-Aha window.
# ---------------------------------------------------------------------------
LONG_MID_VARIANTS: Tuple[LongMidVariant, ...] = (
    # --- su_ke_lai (10) ---
    LongMidVariant(
        "LM_SKL_01",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Chi tiết bước ngoặt này khá nhiều lớp, bạn cứ lưu lại để lát đối chiếu nhé.",
    ),
    LongMidVariant(
        "LM_SKL_02",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Khoảnh khắc vừa rồi là điểm tựa của cả trận đánh, nhớ giữ lại để không quên.",
    ),
    LongMidVariant(
        "LM_SKL_03",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Đoạn chuyển thế này rất hợp kể lại cho người bạn mê sử nghe vào sáng mai đấy.",
    ),
    LongMidVariant(
        "LM_SKL_04",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Nếu biết ai hay hỏi chuyện xưa khúc này, bạn cứ gửi nhẹ cho họ xem cùng.",
    ),
    LongMidVariant(
        "LM_SKL_05",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Cảm ơn bạn đã đi cùng Sử Kể Lại tới đúng chỗ thắt nút quan trọng nhất này.",
    ),
    LongMidVariant(
        "LM_SKL_06",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Rất vui khi có bạn lắng nghe tới tận khúc mở khóa câu chuyện sử cũ hôm nay.",
    ),
    LongMidVariant(
        "LM_SKL_07",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Nếu đứng ở vị trí người cầm quân lúc ấy, bạn có dám chọn nước đi này không?",
    ),
    LongMidVariant(
        "LM_SKL_08",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Theo bạn, yếu tố nào thực sự quyết định cục diện ngay tại thời khắc căng thẳng này?",
    ),
    LongMidVariant(
        "LM_SKL_09",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Từ điểm ngoặt này, Sử Kể Lại sẽ đưa bạn đi sâu vào phần ít sách giáo khoa nhắc.",
    ),
    LongMidVariant(
        "LM_SKL_10",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Nắm được mắt xích này cùng Sử Kể Lại, phần sau của hồ sơ sẽ sáng rõ hẳn.",
    ),

    # --- ban_do_quyen_luc (10) ---
    LongMidVariant(
        "LM_BQL_01",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Mắt xích địa lý vừa rồi rất đáng lưu lại để bạn theo dõi tin quốc tế sau.",
    ),
    LongMidVariant(
        "LM_BQL_02",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Bạn có thể đánh dấu lại điểm thắt cổ chai này, để đối chiếu khi chuỗi cung ứng rung.",
    ),
    LongMidVariant(
        "LM_BQL_03",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Đoạn giải phẫu cơ chế này rất đáng gửi cho người đồng nghiệp hay bàn chuyện kinh tế.",
    ),
    LongMidVariant(
        "LM_BQL_04",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Nếu có người quen quan tâm địa chính trị, chuyển nhẹ góc nhìn vừa rồi cho họ xem.",
    ),
    LongMidVariant(
        "LM_BQL_05",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Cảm ơn bạn đã theo sát từng tầng dữ liệu, của Bản Đồ Quyền Lực tới đúng khúc này.",
    ),
    LongMidVariant(
        "LM_BQL_06",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Rất quý sự kiên nhẫn của bạn, khi đi cùng Bản Đồ Quyền Lực qua phần kỹ thuật khó.",
    ),
    LongMidVariant(
        "LM_BQL_07",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Nhìn trên bản đồ này, theo bạn bên nào đang nắm quyền chủ động lớn hơn ở hiện tại?",
    ),
    LongMidVariant(
        "LM_BQL_08",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Giữa lợi ích ngắn hạn và an toàn dài hạn, bạn nghiêng về phương án nào ở điểm này?",
    ),
    LongMidVariant(
        "LM_BQL_09",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Hiểu xong tầng nền vừa rồi cùng Bản Đồ Quyền Lực, ta mới thấy ván cờ phía sau.",
    ),
    LongMidVariant(
        "LM_BQL_10",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Hãy giữ mạch quan sát này cùng Bản Đồ Quyền Lực, vì tầng tiếp theo mới là đòn quyết định.",
    ),

    # --- generic (26) ---
    LongMidVariant(
        "LM_GEN_01",
        "SAVE_BOOKMARK",
        "generic",
        "Ý cốt lõi vừa rồi khá đắt giá, bạn cứ giữ lại để lúc cần mở ra đối chiếu.",
    ),
    LongMidVariant(
        "LM_GEN_02",
        "SAVE_BOOKMARK",
        "generic",
        "Nếu thấy đoạn giải thích này sáng tỏ, bạn hãy đánh dấu lại để xem lại bất cứ lúc nào.",
    ),
    LongMidVariant(
        "LM_GEN_03",
        "SAVE_BOOKMARK",
        "generic",
        "Bạn có thể lưu tạm mốc này lại, vì đây chính là chìa khóa mở toàn bộ phần sau.",
    ),
    LongMidVariant(
        "LM_GEN_04",
        "SAVE_BOOKMARK",
        "generic",
        "Cất nhẹ điểm chuyển mạch vừa rồi vào danh sách riêng, sẽ giúp bạn nhớ câu chuyện rất lâu.",
    ),
    LongMidVariant(
        "LM_GEN_05",
        "SAVE_BOOKMARK",
        "generic",
        "Một chi tiết nhỏ nhưng xoay ngược cả bức tranh, đáng để bạn lưu lại ngẫm nghĩ.",
    ),
    LongMidVariant(
        "LM_GEN_06",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu chợt nhớ tới ai hay thắc mắc đúng chuyện này, gửi nhẹ cho họ xem cùng bạn nhé.",
    ),
    LongMidVariant(
        "LM_GEN_07",
        "SEND_TO_FRIEND",
        "generic",
        "Đoạn vừa rồi rất hợp mang ra kể cùng một người bạn trong buổi cà phê cuối tuần.",
    ),
    LongMidVariant(
        "LM_GEN_08",
        "SEND_TO_FRIEND",
        "generic",
        "Bạn thử chia sẻ góc nhìn này với một người quen xem họ phản ứng ra sao nhé.",
    ),
    LongMidVariant(
        "LM_GEN_09",
        "SEND_TO_FRIEND",
        "generic",
        "Có những câu chuyện càng kể với bạn hiền càng thấm, đừng ngại chuyển nhẹ cho họ xem.",
    ),
    LongMidVariant(
        "LM_GEN_10",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu quanh bạn có người từng hiểu nhầm điều này, đoạn phân tích vừa rồi sẽ rất hữu ích.",
    ),
    LongMidVariant(
        "LM_GEN_11",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn đã lắng nghe rất kỹ, tới đúng nút giao quan trọng nhất trong bài hôm nay.",
    ),
    LongMidVariant(
        "LM_GEN_12",
        "WARM_APPRECIATION",
        "generic",
        "Rất vui vì bạn vẫn giữ sự tập trung, cùng {channel_name} qua từng lớp phân tích vừa rồi.",
    ),
    LongMidVariant(
        "LM_GEN_13",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn đã không vội lướt qua, mà cùng {channel_name} đi tới tận gốc rễ vấn đề.",
    ),
    LongMidVariant(
        "LM_GEN_14",
        "WARM_APPRECIATION",
        "generic",
        "Thật đáng quý khi có bạn đồng hành bình tâm qua phần giải thích nhiều chi tiết này.",
    ),
    LongMidVariant(
        "LM_GEN_15",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn vì vẫn ở đây cùng {channel_name}, ngay tại thời điểm nút thắt được mở.",
    ),
    LongMidVariant(
        "LM_GEN_16",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Khoảnh khắc vừa rồi có làm bạn thay đổi góc nhìn ban đầu không, để lại vài chữ bên dưới.",
    ),
    LongMidVariant(
        "LM_GEN_17",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Theo cảm nhận của riêng bạn, nguyên nhân sâu xa nhất đằng sau lựa chọn này là gì?",
    ),
    LongMidVariant(
        "LM_GEN_18",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Bạn nghĩ quyết định ở ngã rẽ này là tất yếu, hay vẫn còn lối đi khác khả dĩ hơn?",
    ),
    LongMidVariant(
        "LM_GEN_19",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Nếu là người trong cuộc ngay phút ấy, bạn có chọn bước đi táo bạo tương tự không?",
    ),
    LongMidVariant(
        "LM_GEN_20",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Điểm nào ở đoạn giữa này khiến bạn thấy thuyết phục nhất, chia sẻ ngắn bên dưới nhé.",
    ),
    LongMidVariant(
        "LM_GEN_21",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Đặt giả sử điều kiện ban đầu đổi khác một chút, kết cục liệu có còn giữ nguyên không?",
    ),
    LongMidVariant(
        "LM_GEN_22",
        "CHANNEL_COMPANION",
        "generic",
        "Từ nền tảng vừa dựng xong cùng {channel_name}, nửa sau câu chuyện mới thực sự tăng tốc.",
    ),
    LongMidVariant(
        "LM_GEN_23",
        "CHANNEL_COMPANION",
        "generic",
        "Hãy giữ lấy sợi dây liên kết này cùng {channel_name}, để bước vào phần giải mã tiếp theo.",
    ),
    LongMidVariant(
        "LM_GEN_24",
        "CHANNEL_COMPANION",
        "generic",
        "Chính từ mắt xích này, {channel_name} sẽ mở cho bạn thấy hệ quả kéo dài phía sau.",
    ),
    LongMidVariant(
        "LM_GEN_25",
        "CHANNEL_COMPANION",
        "generic",
        "Đi hết nửa đầu cùng {channel_name}, bức tranh toàn cảnh giờ bắt đầu hiện rõ từng nét.",
    ),
    LongMidVariant(
        "LM_GEN_26",
        "CHANNEL_COMPANION",
        "generic",
        "Giữ nhịp quan sát thật đều nhé, phần thú vị nhất cùng {channel_name} đang mở ra ngay sau đây.",
    ),
    LongMidVariant(
        "LM_GEN_27",
        "SAVE_BOOKMARK",
        "generic",
        "Điểm ngoặt ngay lúc này khá quan trọng, bạn có thể lưu lại để nghe kỹ lần nữa.",
    ),
    LongMidVariant(
        "LM_GEN_28",
        "SAVE_BOOKMARK",
        "generic",
        "Hãy đánh dấu nhanh mốc giữa tập này lại, lát nữa kết nối với đoạn cuối sẽ thấy rất rõ.",
    ),
    LongMidVariant(
        "LM_GEN_29",
        "SAVE_BOOKMARK",
        "generic",
        "Ý vừa nêu ở đây rất đáng giữ lại, nhất là khi bạn muốn đối chiếu với tin mới.",
    ),
    LongMidVariant(
        "LM_GEN_30",
        "SEND_TO_FRIEND",
        "generic",
        "Khúc chuyển ý này mà gửi cho người bạn cùng tần số, chắc chắn cả hai sẽ bàn tới khuya.",
    ),
    LongMidVariant(
        "LM_GEN_31",
        "SEND_TO_FRIEND",
        "generic",
        "Nếu biết ai hay tò mò đúng câu hỏi giữa bài này, bạn gửi nhẹ cho họ xem cùng nhé.",
    ),
    LongMidVariant(
        "LM_GEN_32",
        "SEND_TO_FRIEND",
        "generic",
        "Một ý hay như vậy rất hợp mang kể lại, cho người đồng nghiệp ngồi cạnh bạn vào giờ nghỉ.",
    ),
    LongMidVariant(
        "LM_GEN_33",
        "WARM_APPRECIATION",
        "generic",
        "Cảm ơn bạn vẫn ngồi lại thật bình tâm, để nghe hết bước ngoặt then chốt của câu chuyện.",
    ),
    LongMidVariant(
        "LM_GEN_34",
        "WARM_APPRECIATION",
        "generic",
        "Rất trân trọng sự kiên nhẫn của bạn, khi cùng {channel_name} đi qua tầng giải thích khó nhất.",
    ),
    LongMidVariant(
        "LM_GEN_35",
        "WARM_APPRECIATION",
        "generic",
        "Thật ấm lòng vì giữa chặng dài hôm nay, bạn vẫn lắng nghe từng chi tiết cùng {channel_name}.",
    ),
    LongMidVariant(
        "LM_GEN_36",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Tới đúng điểm rẽ này, bạn nghiêng về giả thuyết nào hơn, ghi ngắn lại bên dưới nhé.",
    ),
    LongMidVariant(
        "LM_GEN_37",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Nếu có mặt ngay giữa cuộc tranh luận lúc ấy, bạn sẽ đặt câu hỏi đầu tiên là gì?",
    ),
    LongMidVariant(
        "LM_GEN_38",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Chi tiết nào ở nửa đầu vừa rồi khiến bạn bất ngờ nhất, chia sẻ vài dòng bên dưới nhé.",
    ),
    LongMidVariant(
        "LM_GEN_39",
        "CHANNEL_COMPANION",
        "generic",
        "Nắm chắc mắt xích này cùng {channel_name}, chúng ta chuẩn bị mở cánh cửa thứ hai phía trước.",
    ),
    LongMidVariant(
        "LM_GEN_40",
        "CHANNEL_COMPANION",
        "generic",
        "Mời bạn đi tiếp chặng sau cùng {channel_name}, nơi mọi mảnh ghép ban đầu khớp lại làm một.",
    ),
)

# ---------------------------------------------------------------------------
# SHORT 9:16 (BRIDGE, CLOSE) PAIRS (76 total: 18 su_ke_lai + 18 ban_do_quyen_luc + 40 generic)
# Every pair obeys: bridge <= 22 syl, close <= 24 syl, bridge + close <= 38 syl
# (also kept compact at ~22-33 syl total so 1.15x TTS fits 50-58s Shorts smoothly).
# ---------------------------------------------------------------------------
SHORT_PAIR_VARIANTS: Tuple[ShortPairVariant, ...] = (
    # --- su_ke_lai (18) ---
    ShortPairVariant(
        "SP_SKL_01",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Bản đầy đủ đang chờ bạn trên Sử Kể Lại.",
        "Lưu lại đoạn sử này để tối rảnh nghe trọn câu chuyện nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_02",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Mạch sử trọn vẹn đã lên sóng trên Sử Kể Lại.",
        "Cất nhẹ tập ngắn này lại để khi cần nhắc nhớ mở ra xem.",
    ),
    ShortPairVariant(
        "SP_SKL_03",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Toàn bộ hồ sơ trận này có trên Sử Kể Lại.",
        "Đánh dấu lại câu chuyện vừa rồi nếu bạn muốn giữ làm tư liệu riêng.",
    ),
    ShortPairVariant(
        "SP_SKL_04",
        "SAVE_BOOKMARK",
        "su_ke_lai",
        "Nghe trọn diễn biến đầy đủ tại Sử Kể Lại.",
        "Giữ lại mảnh ký ức này để hôm khác xem tiếp bản dài cho đã.",
    ),
    ShortPairVariant(
        "SP_SKL_05",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Câu chuyện trọn vẹn đã mở sẵn trên Sử Kể Lại.",
        "Gửi nhẹ cho đứa bạn hay hỏi chuyện sử cùng bạn tối nay nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_06",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Xem toàn cảnh ván cờ năm ấy trên Sử Kể Lại.",
        "Chuyển cho người bạn mê lịch sử cạnh bạn để cùng bàn cho vui.",
    ),
    ShortPairVariant(
        "SP_SKL_07",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Bản kể dài hơn đang đợi bạn tại Sử Kể Lại.",
        "Gửi cho một người quen biết đâu họ chưa từng nghe chi tiết này.",
    ),
    ShortPairVariant(
        "SP_SKL_08",
        "SEND_TO_FRIEND",
        "su_ke_lai",
        "Mở tiếp hồ sơ đầy đủ ngay trên Sử Kể Lại.",
        "Nhắc nhẹ người bạn thân cùng xem chi tiết hiếm có khó tìm này nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_09",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Ghé Sử Kể Lại nghe trọn bức tranh năm xưa.",
        "Cảm ơn bạn đã dừng lại một phút lắng nghe chuyện cha ông hôm nay.",
    ),
    ShortPairVariant(
        "SP_SKL_10",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Trọn tập giải mã đang có trên kênh Sử Kể Lại.",
        "Rất quý một phút bình tâm bạn vừa dành cho trang sử nhỏ này.",
    ),
    ShortPairVariant(
        "SP_SKL_11",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Đón nghe bản dài sâu hơn tại Sử Kể Lại.",
        "Cảm ơn bạn đã đi tới giây cuối cùng của lát cắt lịch sử này.",
    ),
    ShortPairVariant(
        "SP_SKL_12",
        "WARM_APPRECIATION",
        "su_ke_lai",
        "Toàn bộ bối cảnh trận đánh nằm trên Sử Kể Lại.",
        "Thật ấm lòng khi có bạn dừng lại nghe hết câu chuyện xưa vừa rồi.",
    ),
    ShortPairVariant(
        "SP_SKL_13",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Xem bản giải phẫu đầy đủ trên Sử Kể Lại.",
        "Bạn thấy nước đi nào ở trận ấy táo bạo nhất, kể dưới bình luận nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_14",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Bản dài mổ xẻ từng giờ đã có trên Sử Kể Lại.",
        "Nếu đặt mình vào thế trận năm ấy, bạn có chọn giống tiền nhân không?",
    ),
    ShortPairVariant(
        "SP_SKL_15",
        "THOUGHTFUL_COMMENT",
        "su_ke_lai",
        "Tìm câu trả lời trọn vẹn hơn tại Sử Kể Lại.",
        "Chi tiết nào vừa rồi khiến bạn bất ngờ nhất, để lại một dòng nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_16",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Hồ sơ đầy đủ đang mở trên kênh Sử Kể Lại.",
        "Nán lại cùng Sử Kể Lại qua nhiều lát cắt lịch sử sống động khác nhé.",
    ),
    ShortPairVariant(
        "SP_SKL_17",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Nghe trọn câu chuyện gốc tại góc nhỏ Sử Kể Lại.",
        "Hẹn gặp lại bạn ở trang sử kỳ tới trên Sử Kể Lại mỗi ngày.",
    ),
    ShortPairVariant(
        "SP_SKL_18",
        "CHANNEL_COMPANION",
        "su_ke_lai",
        "Bản dài chi tiết đã lên kệ của Sử Kể Lại.",
        "Giữ thói quen ghé Sử Kể Lại để cùng đọc tiếp chuyện cũ nước mình.",
    ),

    # --- ban_do_quyen_luc (18) ---
    ShortPairVariant(
        "SP_BQL_01",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Xem trọn bức tranh bản đồ trên Bản Đồ Quyền Lực.",
        "Lưu lại điểm nghẽn này để lúc đọc tin thế giới dễ đối chiếu.",
    ),
    ShortPairVariant(
        "SP_BQL_02",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Hồ sơ đầy đủ đã có trên Bản Đồ Quyền Lực.",
        "Cất nhẹ video này lại vì con số vừa rồi còn nhắc nhiều về sau.",
    ),
    ShortPairVariant(
        "SP_BQL_03",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Mở bản phân tích dài tại Bản Đồ Quyền Lực.",
        "Đánh dấu lại tấm bản đồ ngắn này để tối rảnh xem trọn tập dài.",
    ),
    ShortPairVariant(
        "SP_BQL_04",
        "SAVE_BOOKMARK",
        "ban_do_quyen_luc",
        "Toàn bộ chuỗi cung ứng nằm trên Bản Đồ Quyền Lực.",
        "Giữ lại lát cắt này bên mình khi cần tra nhanh nút thắt địa lý.",
    ),
    ShortPairVariant(
        "SP_BQL_05",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Xem toàn cảnh ván cờ tại Bản Đồ Quyền Lực.",
        "Gửi cho người bạn hay bàn chuyện thế giới cùng xem góc nhìn này.",
    ),
    ShortPairVariant(
        "SP_BQL_06",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Bản điều tra đầy đủ đang chờ ở Bản Đồ Quyền Lực.",
        "Chuyển nhẹ cho đồng nghiệp hay hỏi vì sao giá cả thế giới biến động.",
    ),
    ShortPairVariant(
        "SP_BQL_07",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Theo dõi bản đầy đủ ngay trên Bản Đồ Quyền Lực.",
        "Gửi cho một người bạn thích đọc vị bàn cờ địa chính trị nhé.",
    ),
    ShortPairVariant(
        "SP_BQL_08",
        "SEND_TO_FRIEND",
        "ban_do_quyen_luc",
        "Mạch phân tích trọn vẹn nằm trên Bản Đồ Quyền Lực.",
        "Chia nhẹ đoạn này cho người quen cũng đang quan tâm kinh tế toàn cầu.",
    ),
    ShortPairVariant(
        "SP_BQL_09",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Khám phá bản đầy đủ trên Bản Đồ Quyền Lực.",
        "Cảm ơn bạn đã dành một phút tỉnh táo đọc vị thế giới hôm nay.",
    ),
    ShortPairVariant(
        "SP_BQL_10",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Bản dài giải mã sâu nằm tại Bản Đồ Quyền Lực.",
        "Rất quý sự tập trung của bạn qua từng lớp dữ kiện vừa rồi.",
    ),
    ShortPairVariant(
        "SP_BQL_11",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Xem trọn hồ sơ gốc trên Bản Đồ Quyền Lực.",
        "Cảm ơn bạn đã nán lại tới hết lát cắt địa lý đầy thú vị này.",
    ),
    ShortPairVariant(
        "SP_BQL_12",
        "WARM_APPRECIATION",
        "ban_do_quyen_luc",
        "Nghe trọn chuỗi phân tích ở Bản Đồ Quyền Lực.",
        "Trân trọng một phút điềm tĩnh bạn vừa dành cùng chúng mình hôm nay.",
    ),
    ShortPairVariant(
        "SP_BQL_13",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Xem đầy đủ các kịch bản tại Bản Đồ Quyền Lực.",
        "Theo bạn, điểm nghẽn này còn siết chặt thêm trong vài năm tới không?",
    ),
    ShortPairVariant(
        "SP_BQL_14",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Bản dài mổ xẻ đủ tầng đã có trên Bản Đồ Quyền Lực.",
        "Bạn thấy quân bài nào trong cơ chế vừa rồi khó thay thế nhất?",
    ),
    ShortPairVariant(
        "SP_BQL_15",
        "THOUGHTFUL_COMMENT",
        "ban_do_quyen_luc",
        "Đọc tiếp bức tranh lớn trên Bản Đồ Quyền Lực.",
        "Góc nhìn của bạn về nút thắt vừa rồi ra sao, góp lời bên dưới nhé.",
    ),
    ShortPairVariant(
        "SP_BQL_16",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Mời bạn xem bản đầy đủ trên Bản Đồ Quyền Lực.",
        "Đồng hành cùng Bản Đồ Quyền Lực để mở tiếp nhiều điểm nóng khác.",
    ),
    ShortPairVariant(
        "SP_BQL_17",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Toàn cảnh bản đồ lớn đã lên sóng Bản Đồ Quyền Lực.",
        "Hẹn gặp bạn ở những hồ sơ địa chính trị tiếp theo trên kênh.",
    ),
    ShortPairVariant(
        "SP_BQL_18",
        "CHANNEL_COMPANION",
        "ban_do_quyen_luc",
        "Xem câu chuyện trọn vẹn ngay trên Bản Đồ Quyền Lực.",
        "Ghé Bản Đồ Quyền Lực mỗi ngày để nhìn rõ hơn mạch ngầm thế giới.",
    ),

    # --- generic (40: 8 per category, using {channel_name}) ---
    ShortPairVariant(
        "SP_GEN_01",
        "SAVE_BOOKMARK",
        "generic",
        "Bản đầy đủ đang chờ bạn trên {channel_name}.",
        "Lưu nhẹ lại nếu tối nay bạn muốn nghe hết bản dài nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_02",
        "SAVE_BOOKMARK",
        "generic",
        "Câu chuyện trọn vẹn đã lên sóng {channel_name}.",
        "Cất lại tập ngắn này để lúc rảnh mở bản đầy đủ xem tiếp.",
    ),
    ShortPairVariant(
        "SP_GEN_03",
        "SAVE_BOOKMARK",
        "generic",
        "Xem phần giải mã đầy đủ tại {channel_name}.",
        "Đánh dấu lại đoạn này để khi cần đối chiếu mở ra thật nhanh.",
    ),
    ShortPairVariant(
        "SP_GEN_04",
        "SAVE_BOOKMARK",
        "generic",
        "Toàn bộ bức tranh lớn có trên {channel_name}.",
        "Giữ lại một chút nếu chi tiết vừa rồi đáng để bạn nhớ lâu.",
    ),
    ShortPairVariant(
        "SP_GEN_05",
        "SAVE_BOOKMARK",
        "generic",
        "Nghe bản chi tiết hơn ngay trên {channel_name}.",
        "Bạn cứ lưu gọn lại cho buổi tối thảnh thơi cuối tuần sắp tới.",
    ),
    ShortPairVariant(
        "SP_GEN_06",
        "SAVE_BOOKMARK",
        "generic",
        "Phần phân tích sâu hơn nằm tại {channel_name}.",
        "Lưu lại video này kẻo trôi mất ý hay bạn vừa nghe xong nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_07",
        "SAVE_BOOKMARK",
        "generic",
        "Mở trọn tập dài để hiểu sâu trên {channel_name}.",
        "Cất tạm vào danh sách riêng để tối về nghe nốt câu chuyện.",
    ),
    ShortPairVariant(
        "SP_GEN_08",
        "SAVE_BOOKMARK",
        "generic",
        "Hồ sơ trọn vẹn đã mở sẵn trên {channel_name}.",
        "Giữ lại mảnh ghép nhỏ này làm tư liệu riêng cho mình bạn nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_09",
        "SEND_TO_FRIEND",
        "generic",
        "Xem tiếp bản đầy đủ ngay trên {channel_name}.",
        "Gửi cho người bạn hợp gu cạnh bạn để cùng bàn luận nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_10",
        "SEND_TO_FRIEND",
        "generic",
        "Bản kể sâu và đủ nhất đang ở {channel_name}.",
        "Chuyển nhẹ cho một người quen biết đâu họ đang tìm đúng ý này.",
    ),
    ShortPairVariant(
        "SP_GEN_11",
        "SEND_TO_FRIEND",
        "generic",
        "Khám phá câu chuyện trọn vẹn tại {channel_name}.",
        "Gửi cho đứa bạn hay thắc mắc chuyện này cùng xem tối nay đi.",
    ),
    ShortPairVariant(
        "SP_GEN_12",
        "SEND_TO_FRIEND",
        "generic",
        "Đón xem toàn cảnh sự việc trên {channel_name}.",
        "Nhắc khẽ một người bạn thân vào nghe chung đoạn ngắn thú vị này.",
    ),
    ShortPairVariant(
        "SP_GEN_13",
        "SEND_TO_FRIEND",
        "generic",
        "Bản dài nhiều góc nhìn hơn có ở {channel_name}.",
        "Nếu nhớ ngay tới ai khi nghe đoạn này, gửi cho họ xem cùng.",
    ),
    ShortPairVariant(
        "SP_GEN_14",
        "SEND_TO_FRIEND",
        "generic",
        "Mạch chuyện đầy đủ đã nằm trên {channel_name}.",
        "Chuyền tay câu chuyện nhỏ này cho người bạn hay trò chuyện cùng bạn.",
    ),
    ShortPairVariant(
        "SP_GEN_15",
        "SEND_TO_FRIEND",
        "generic",
        "Tìm hiểu phần còn lại ngay trên {channel_name}.",
        "Một câu chuyện hay gửi đúng người quen sẽ còn dư âm rất lâu.",
    ),
    ShortPairVariant(
        "SP_GEN_16",
        "SEND_TO_FRIEND",
        "generic",
        "Nghe trọn diễn biến đầy đủ ở kênh {channel_name}.",
        "Chia nhẹ cho người bạn đồng điệu để câu chuyện thêm nhiều góc nhìn.",
    ),
    ShortPairVariant(
        "SP_GEN_17",
        "WARM_APPRECIATION",
        "generic",
        "Bản đầy đủ đang đợi bạn trên kênh {channel_name}.",
        "Cảm ơn bạn đã dừng lại nghe trọn một phút thật trọn vẹn hôm nay.",
    ),
    ShortPairVariant(
        "SP_GEN_18",
        "WARM_APPRECIATION",
        "generic",
        "Mời bạn nghe phần sâu hơn tại {channel_name}.",
        "Rất quý khoảng thời gian ngắn bạn vừa dành cho câu chuyện này.",
    ),
    ShortPairVariant(
        "SP_GEN_19",
        "WARM_APPRECIATION",
        "generic",
        "Toàn bộ giải đáp đang có ở {channel_name}.",
        "Cảm ơn bạn đã lắng nghe bình tâm giữa nhịp lướt vội vàng ngoài kia.",
    ),
    ShortPairVariant(
        "SP_GEN_20",
        "WARM_APPRECIATION",
        "generic",
        "Xem trọn bức tranh hoàn chỉnh trên {channel_name}.",
        "Trân trọng từng giây bạn đi cùng chúng mình đến tận điểm kết này.",
    ),
    ShortPairVariant(
        "SP_GEN_21",
        "WARM_APPRECIATION",
        "generic",
        "Câu chuyện đủ đầy hơn nằm trên {channel_name}.",
        "Cảm ơn bạn vì luôn giữ sự tò mò tỉnh táo trong từng tập ngắn.",
    ),
    ShortPairVariant(
        "SP_GEN_22",
        "WARM_APPRECIATION",
        "generic",
        "Ghé {channel_name} để mở tiếp phần phân tích dài.",
        "Thật vui khi được kể một chi tiết đáng nhớ cho bạn nghe hôm nay.",
    ),
    ShortPairVariant(
        "SP_GEN_23",
        "WARM_APPRECIATION",
        "generic",
        "Bản đầy đủ đã lên sóng trên {channel_name}.",
        "Cảm ơn bạn đã nán lại lắng nghe tới đúng câu cuối cùng này nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_24",
        "WARM_APPRECIATION",
        "generic",
        "Xem tiếp câu trả lời gốc tại {channel_name}.",
        "Rất cảm ơn sự đồng hành nhẹ nhàng của bạn trong suốt một phút qua.",
    ),
    ShortPairVariant(
        "SP_GEN_25",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Bản giải mã dài hơn nằm trên {channel_name}.",
        "Điều gì ở đoạn vừa rồi khiến bạn bất ngờ nhất, viết xuống nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_26",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Mở trọn bối cảnh câu chuyện tại {channel_name}.",
        "Bạn đồng tình hay còn băn khoăn chỗ nào, để lại vài chữ bên dưới.",
    ),
    ShortPairVariant(
        "SP_GEN_27",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Xem bản phân tích đầy đủ trên {channel_name}.",
        "Nếu đặt mình vào tình huống ấy, bạn sẽ chọn hướng xử lý nào?",
    ),
    ShortPairVariant(
        "SP_GEN_28",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Đón xem toàn bộ lập luận tại {channel_name}.",
        "Góc nhìn riêng của bạn về nút thắt này là gì, kể bên dưới nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_29",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Bản dài đi sâu từng chi tiết trên {channel_name}.",
        "Một câu hỏi nhỏ bạn muốn bàn thêm, cứ gửi lại dưới bình luận.",
    ),
    ShortPairVariant(
        "SP_GEN_30",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Theo dõi tiếp câu chuyện gốc ở {channel_name}.",
        "Theo bạn, yếu tố nào thực sự xoay chuyển kết cục vừa kể trên?",
    ),
    ShortPairVariant(
        "SP_GEN_31",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Mời bạn xem trọn tập dài trên {channel_name}.",
        "Mảnh ghép nào còn thiếu theo suy nghĩ của bạn, chia sẻ cùng nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_32",
        "THOUGHTFUL_COMMENT",
        "generic",
        "Tìm hiểu tận gốc cơ chế ngay tại {channel_name}.",
        "Bạn nghĩ bài học lớn nhất đọng lại sau một phút vừa rồi là gì?",
    ),
    ShortPairVariant(
        "SP_GEN_33",
        "CHANNEL_COMPANION",
        "generic",
        "Mời bạn ghé {channel_name} xem bản đầy đủ.",
        "Nán lại đồng hành cùng {channel_name} qua nhiều câu chuyện mới nữa nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_34",
        "CHANNEL_COMPANION",
        "generic",
        "Bản dài chuyên sâu đã có trên {channel_name}.",
        "Hẹn gặp lại bạn giữa những góc nhìn sáng rõ hơn trên kênh.",
    ),
    ShortPairVariant(
        "SP_GEN_35",
        "CHANNEL_COMPANION",
        "generic",
        "Đón xem tập đầy đủ ngay trên {channel_name}.",
        "Giữ kết nối nhẹ nhàng cùng {channel_name} cho những tối tiếp theo nhé.",
    ),
    ShortPairVariant(
        "SP_GEN_36",
        "CHANNEL_COMPANION",
        "generic",
        "Toàn cảnh hồ sơ đang mở trên {channel_name}.",
        "Ta sẽ còn gặp lại nhau ở nhiều câu chuyện sâu sắc hơn thế nữa.",
    ),
    ShortPairVariant(
        "SP_GEN_37",
        "CHANNEL_COMPANION",
        "generic",
        "Xem trọn câu chuyện lớn tại {channel_name}.",
        "Mong vẫn được gặp bạn mỗi ngày trong góc kể chuyện của {channel_name}.",
    ),
    ShortPairVariant(
        "SP_GEN_38",
        "CHANNEL_COMPANION",
        "generic",
        "Khám phá bản đầy đủ ở kênh {channel_name}.",
        "Cánh cửa của {channel_name} luôn chờ bạn quay lại bất cứ lúc nào.",
    ),
    ShortPairVariant(
        "SP_GEN_39",
        "CHANNEL_COMPANION",
        "generic",
        "Nghe tiếp phần phân tích gốc trên {channel_name}.",
        "Cùng {channel_name} đi tiếp sang nhiều lát cắt bất ngờ ở kỳ sau.",
    ),
    ShortPairVariant(
        "SP_GEN_40",
        "CHANNEL_COMPANION",
        "generic",
        "Trọn tập dài đang sẵn sàng tại {channel_name}.",
        "Giữ một góc nhỏ cho {channel_name} để cùng mở thêm nhiều điều hay.",
    ),
)


def resolve_channel_name(channel_id: str, channel_name: Optional[str] = None) -> str:
    """Resolve human-readable Vietnamese channel display name."""
    if channel_name and channel_name.strip():
        return channel_name.strip()
    key = (channel_id or "").strip().lower()
    if key in CHANNEL_NAME_MAP:
        return CHANNEL_NAME_MAP[key]
    words = [w.capitalize() for w in re.split(r"[_\-\s]+", key) if w]
    return " ".join(words) if words else "Kênh Của Bạn"


def _render_text(template: str, channel_name: str) -> str:
    return template.replace("{channel_name}", channel_name).strip()


def _check_banned_and_tts(text: str, label: str, errors: List[str]) -> None:
    if not text or not text.strip():
        errors.append(f"{label}: empty text")
        return
    for phrase in DEFAULT_BANNED_CTA_PHRASES + EXTRA_BANNED_CTA_PHRASES:
        if _find_phrase_insensitive(phrase, text):
            errors.append(f"{label}: contains banned phrase '{phrase}' in '{text}'")
    if re.search(r"[\d%/]", text):
        errors.append(f"{label}: contains digits or forbidden symbol in tts_text: '{text}'")
    unnorm = detect_unnormalized_tokens(text)
    if unnorm:
        errors.append(f"{label}: unnormalized TTS tokens {unnorm} in '{text}'")


def validate_cta_selection(selection: Dict[str, Any]) -> List[str]:
    """Validate a single selected/assembled CTA payload against all rules & `lint_cta()`."""
    errors: List[str] = []
    fmt = str(selection.get("format_profile") or "")
    cat = str(selection.get("category") or "")
    if cat not in CTA_CATEGORIES:
        errors.append(f"CTA_INVALID_CATEGORY: '{cat}' not in {CTA_CATEGORIES}")

    close = str(selection.get("close") or "").strip()
    bridge = str(selection.get("bridge") or "").strip()
    mid_cta = selection.get("mid_cta")

    close_tts = str(selection.get("close_tts") or close).strip()
    bridge_tts = str(selection.get("bridge_tts") or bridge).strip()
    mid_tts = str(selection.get("mid_cta_tts") or mid_cta or "").strip()

    _check_banned_and_tts(close_tts, "close", errors)

    close_syl = count_syllables_whitespace(close)
    if fmt == "short_9x16":
        _check_banned_and_tts(bridge_tts, "bridge", errors)
        bridge_syl = count_syllables_whitespace(bridge)
        if bridge_syl > MAX_BRIDGE_SYLLABLES:
            errors.append(f"SHORT_BRIDGE_TOO_LONG: {bridge_syl} > {MAX_BRIDGE_SYLLABLES}")
        if close_syl > MAX_CLOSE_SYLLABLES:
            errors.append(f"SHORT_CLOSE_TOO_LONG: {close_syl} > {MAX_CLOSE_SYLLABLES}")
        if bridge_syl + close_syl > MAX_SHORT_OUTRO_SYLLABLES:
            errors.append(
                f"SHORT_OUTRO_TOO_LONG: {bridge_syl + close_syl} > {MAX_SHORT_OUTRO_SYLLABLES}"
            )
        if mid_cta is not None:
            errors.append("SHORT_FORBIDS_MID_CTA: mid_cta must be None for short_9x16")
        combined_outro = f"{close} {bridge}".strip()
        brief = {
            "format_profile": "short_9x16",
            "parent_long_id": "synthetic-parent-long",
            "cta_plan": {"bridge": bridge, "close": close, "mid_cta": None},
        }
        content = {
            "scenes": [
                {"id": "SC01", "narration": "Mở đầu ngắn gọn mở khóa vấn đề ngay lập tức."},
                {"id": "SC02", "narration": f"Kết luận lại mạch phân tích cốt lõi. {combined_outro}"},
            ]
        }
        timings = {"total_duration": 54.0, "close_start": 47.0, "bridge_start": 50.5}
    elif fmt == "long_16x9":
        if not (LONG_CLOSE_MIN_SYLLABLES <= close_syl <= LONG_CLOSE_MAX_SYLLABLES):
            errors.append(
                f"LONG_CLOSE_SYLLABLES_OUT_OF_RANGE: {close_syl} not in "
                f"[{LONG_CLOSE_MIN_SYLLABLES}, {LONG_CLOSE_MAX_SYLLABLES}] ('{close}')"
            )
        if mid_cta is not None:
            mid_str = str(mid_cta).strip()
            _check_banned_and_tts(mid_tts, "mid_cta", errors)
            mid_syl = count_syllables_whitespace(mid_str)
            if not (LONG_MID_MIN_SYLLABLES <= mid_syl <= LONG_MID_MAX_SYLLABLES):
                errors.append(
                    f"LONG_MID_SYLLABLES_OUT_OF_RANGE: {mid_syl} not in "
                    f"[{LONG_MID_MIN_SYLLABLES}, {LONG_MID_MAX_SYLLABLES}] ('{mid_str}')"
                )
        brief = {
            "format_profile": "long_16x9",
            "cta_plan": {"bridge": "", "close": close, "mid_cta": mid_cta},
        }
        scenes = [{"id": "SC01", "narration": "Mở đầu bằng bối cảnh rõ ràng và mốc thời gian cụ thể."}]
        if mid_cta:
            scenes.append({"id": "SC02", "narration": f"Đây là điểm xoay chuyển nhận thức. {mid_cta}"})
        scenes.append({"id": "SC03", "narration": f"{close} Câu hỏi mở cho tập sau còn bỏ ngỏ."})
        content = {"scenes": scenes}
        timings = {
            "total_duration": 900.0,
            "mid_cta_start": 370.0 if mid_cta else None,
            "close_start": 880.0,
        }
    else:
        errors.append(f"CTA_UNKNOWN_FORMAT: '{fmt}'")
        return errors

    lint_errors = lint_cta(brief, content, timings=timings)
    errors.extend(lint_errors)
    return errors


def validate_variant_bank() -> List[str]:
    """Validate 100% of built-in Short, Long Close, and Long Mid variants across scopes."""
    errors: List[str] = []
    seen_ids: set[str] = set()
    seen_texts: set[str] = set()

    sample_channels = {
        "su_ke_lai": "Sử Kể Lại",
        "ban_do_quyen_luc": "Bản Đồ Quyền Lực",
        "generic": "Não Lười",
    }

    for v in LONG_CLOSE_VARIANTS:
        if v.variant_id in seen_ids:
            errors.append(f"DUPLICATE_VARIANT_ID: {v.variant_id}")
        seen_ids.add(v.variant_id)
        norm = v.close.strip().lower()
        if norm in seen_texts:
            errors.append(f"DUPLICATE_LONG_CLOSE_TEXT: {v.variant_id}")
        seen_texts.add(norm)
        ch_name = sample_channels.get(v.channel_scope, "Não Lười")
        rendered = _render_text(v.close, ch_name)
        errs = validate_cta_selection(
            {
                "format_profile": "long_16x9",
                "category": v.category,
                "close": rendered,
                "close_tts": rendered,
                "mid_cta": None,
            }
        )
        errors.extend(f"[{v.variant_id}] {e}" for e in errs)

    for v in LONG_MID_VARIANTS:
        if v.variant_id in seen_ids:
            errors.append(f"DUPLICATE_VARIANT_ID: {v.variant_id}")
        seen_ids.add(v.variant_id)
        norm = v.mid_cta.strip().lower()
        if norm in seen_texts:
            errors.append(f"DUPLICATE_LONG_MID_TEXT: {v.variant_id}")
        seen_texts.add(norm)
        ch_name = sample_channels.get(v.channel_scope, "Não Lười")
        rendered_mid = _render_text(v.mid_cta, ch_name)
        rendered_close = _render_text(LONG_CLOSE_VARIANTS[-1].close, ch_name)
        errs = validate_cta_selection(
            {
                "format_profile": "long_16x9",
                "category": v.category,
                "close": rendered_close,
                "close_tts": rendered_close,
                "mid_cta": rendered_mid,
                "mid_cta_tts": rendered_mid,
            }
        )
        errors.extend(f"[{v.variant_id}] {e}" for e in errs)

    for v in SHORT_PAIR_VARIANTS:
        if v.variant_id in seen_ids:
            errors.append(f"DUPLICATE_VARIANT_ID: {v.variant_id}")
        seen_ids.add(v.variant_id)
        pair_key = f"{v.bridge.strip().lower()} || {v.close.strip().lower()}"
        if pair_key in seen_texts:
            errors.append(f"DUPLICATE_SHORT_PAIR_TEXT: {v.variant_id}")
        seen_texts.add(pair_key)
        ch_name = sample_channels.get(v.channel_scope, "Não Lười")
        errs = validate_cta_selection(
            {
                "format_profile": "short_9x16",
                "category": v.category,
                "bridge": _render_text(v.bridge, ch_name),
                "bridge_tts": _render_text(v.bridge, ch_name),
                "close": _render_text(v.close, ch_name),
                "close_tts": _render_text(v.close, ch_name),
                "mid_cta": None,
            }
        )
        errors.extend(f"[{v.variant_id}] {e}" for e in errs)

    return errors


def load_ledger(ledger_path: Optional[Path | str] = DEFAULT_LEDGER_PATH) -> Dict[str, Any]:
    """Load rotation ledger JSON or initialize an empty ledger structure."""
    if ledger_path is None:
        return {"schema_version": "1.0", "entries": []}
    p = Path(ledger_path)
    if not p.is_file():
        return {"schema_version": "1.0", "entries": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return {"schema_version": "1.0", "entries": []}
    return data


def save_ledger(ledger: Dict[str, Any], ledger_path: Path | str) -> Path:
    """Atomically persist rotation ledger JSON."""
    p = Path(ledger_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    payload = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".cta_ledger_", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, p)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return p


def _category_priority_order(last_category: Optional[str]) -> List[str]:
    if last_category and last_category in CTA_CATEGORIES:
        start_idx = (CTA_CATEGORIES.index(last_category) + 1) % len(CTA_CATEGORIES)
        ordered = [CTA_CATEGORIES[(start_idx + i) % len(CTA_CATEGORIES)] for i in range(len(CTA_CATEGORIES))]
        return [c for c in ordered if c != last_category]
    return list(CTA_CATEGORIES)


def _pick_variant(
    candidates: List[Any],
    *,
    channel_id: str,
    last_category: Optional[str],
    recent_ids: set[str],
    global_used_ids: set[str],
    prefer_channel_soul: bool,
    avoid_category: Optional[str] = None,
    seed_offset: int = 0,
) -> Any:
    cat_order = _category_priority_order(last_category)
    if avoid_category and avoid_category in cat_order and len(cat_order) > 1:
        cat_order = [c for c in cat_order if c != avoid_category] + [avoid_category]

    eligible = [c for c in candidates if c.variant_id not in recent_ids]
    if last_category:
        no_adj = [c for c in eligible if c.category != last_category]
        if no_adj:
            eligible = no_adj

    if not eligible:
        raise RuntimeError(
            f"CTA_POOL_EXHAUSTED: no variant outside min_gap window ({len(recent_ids)} recent ids)"
        )

    cat_rank = {cat: idx for idx, cat in enumerate(cat_order)}

    def _sort_key(item: Any) -> Tuple[int, int, int, int]:
        c_rank = cat_rank.get(item.category, len(CTA_CATEGORIES))
        glob_rank = 1 if item.variant_id in global_used_ids else 0
        if prefer_channel_soul:
            scope_rank = 0 if item.channel_scope == channel_id else 1
        else:
            scope_rank = 0 if item.channel_scope == "generic" else 1
        idx = candidates.index(item)
        rotated_idx = (idx - seed_offset) % max(1, len(candidates))
        return (c_rank, glob_rank, scope_rank, rotated_idx)

    eligible.sort(key=_sort_key)
    return eligible[0]


def select_cta(
    *,
    channel_id: str,
    format_profile: str,
    episode_id: str,
    channel_name: Optional[str] = None,
    include_mid_cta: bool = True,
    ledger_path: Optional[Path | str] = DEFAULT_LEDGER_PATH,
    min_gap: int = DEFAULT_MIN_GAP,
    persist: bool = True,
    prefer_channel_soul: bool = True,
    seed_offset: int = 0,
    max_combined_syllables: Optional[int] = None,
    ledger_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Select a deterministic, non-repeating, category-alternating subtle CTA.

    Returns an assignment dictionary ready for `brief["cta_plan"]`, TTS synthesis,
    and `cta_assignments_master_*.json`.
    """
    if format_profile not in ("short_9x16", "long_16x9"):
        raise ValueError(f"Unsupported format_profile: {format_profile!r}")

    resolved_name = resolve_channel_name(channel_id, channel_name)
    ledger = ledger_state if ledger_state is not None else load_ledger(ledger_path)
    entries: List[Dict[str, Any]] = ledger.setdefault("entries", [])

    # Idempotent lookup if episode_id already logged for same channel/format
    for existing in entries:
        if (
            existing.get("episode_id") == episode_id
            and existing.get("channel_id") == channel_id
            and existing.get("format_profile") == format_profile
        ):
            return dict(existing)

    stream_history = [
        e for e in entries if e.get("channel_id") == channel_id and e.get("format_profile") == format_profile
    ]
    last_category = stream_history[-1].get("category") if stream_history else None
    recent_ids = {str(e.get("variant_id")) for e in stream_history[-min_gap:] if e.get("variant_id")}
    global_used_ids = {str(e.get("variant_id")) for e in entries if e.get("variant_id")}

    allowed_scopes = {channel_id, "generic"} if channel_id in CHANNEL_NAME_MAP else {"generic"}

    if format_profile == "short_9x16":
        pool = [v for v in SHORT_PAIR_VARIANTS if v.channel_scope in allowed_scopes]
        if max_combined_syllables is not None:
            filtered = [
                v
                for v in pool
                if count_syllables_whitespace(_render_text(v.bridge, resolved_name))
                + count_syllables_whitespace(_render_text(v.close, resolved_name))
                <= max_combined_syllables
            ]
            if filtered:
                pool = filtered
        picked = _pick_variant(
            pool,
            channel_id=channel_id,
            last_category=last_category,
            recent_ids=recent_ids,
            global_used_ids=global_used_ids,
            prefer_channel_soul=prefer_channel_soul,
            seed_offset=seed_offset,
        )
        bridge_text = _render_text(picked.bridge, resolved_name)
        close_text = _render_text(picked.close, resolved_name)
        bridge_syl = count_syllables_whitespace(bridge_text)
        close_syl = count_syllables_whitespace(close_text)
        selection: Dict[str, Any] = {
            "episode_id": episode_id,
            "channel_id": channel_id,
            "channel_name": resolved_name,
            "format_profile": "short_9x16",
            "category": picked.category,
            "mid_category": None,
            "variant_id": picked.variant_id,
            "mid_variant_id": None,
            "channel_scope": picked.channel_scope,
            "bridge": bridge_text,
            "close": close_text,
            "mid_cta": None,
            "bridge_tts": bridge_text,
            "close_tts": close_text,
            "mid_cta_tts": None,
            "combined_tts_text": f"{close_text} {bridge_text}".strip(),
            "syllables": {
                "bridge": bridge_syl,
                "close": close_syl,
                "bridge_plus_close": bridge_syl + close_syl,
                "mid_cta": 0,
            },
            "placement_window": {
                "short_final_pct_min": 12,
                "short_final_pct_max": 15,
                "min_start_pct": 85,
            },
            "cta_plan": {
                "bridge": bridge_text,
                "close": close_text,
                "mid_cta": None,
            },
        }
    else:
        close_pool = [v for v in LONG_CLOSE_VARIANTS if v.channel_scope in allowed_scopes]
        picked_close = _pick_variant(
            close_pool,
            channel_id=channel_id,
            last_category=last_category,
            recent_ids=recent_ids,
            global_used_ids=global_used_ids,
            prefer_channel_soul=prefer_channel_soul,
            seed_offset=seed_offset,
        )
        close_text = _render_text(picked_close.close, resolved_name)
        close_syl = count_syllables_whitespace(close_text)

        mid_text: Optional[str] = None
        mid_variant_id: Optional[str] = None
        mid_category: Optional[str] = None
        mid_syl = 0
        if include_mid_cta:
            mid_pool = [v for v in LONG_MID_VARIANTS if v.channel_scope in allowed_scopes]
            recent_mid_ids = {
                str(e.get("mid_variant_id")) for e in stream_history[-min_gap:] if e.get("mid_variant_id")
            }
            global_mid_ids = {str(e.get("mid_variant_id")) for e in entries if e.get("mid_variant_id")}
            last_mid_cat = next(
                (e.get("mid_category") for e in reversed(stream_history) if e.get("mid_category")),
                None,
            )
            picked_mid = _pick_variant(
                mid_pool,
                channel_id=channel_id,
                last_category=last_mid_cat,
                recent_ids=recent_mid_ids,
                global_used_ids=global_mid_ids,
                prefer_channel_soul=prefer_channel_soul,
                avoid_category=picked_close.category,
                seed_offset=seed_offset,
            )
            mid_text = _render_text(picked_mid.mid_cta, resolved_name)
            mid_variant_id = picked_mid.variant_id
            mid_category = picked_mid.category
            mid_syl = count_syllables_whitespace(mid_text)

        selection = {
            "episode_id": episode_id,
            "channel_id": channel_id,
            "channel_name": resolved_name,
            "format_profile": "long_16x9",
            "category": picked_close.category,
            "mid_category": mid_category,
            "variant_id": picked_close.variant_id,
            "mid_variant_id": mid_variant_id,
            "channel_scope": picked_close.channel_scope,
            "bridge": "",
            "close": close_text,
            "mid_cta": mid_text,
            "bridge_tts": "",
            "close_tts": close_text,
            "mid_cta_tts": mid_text,
            "combined_tts_text": f"{mid_text} ... {close_text}".strip() if mid_text else close_text,
            "syllables": {
                "bridge": 0,
                "close": close_syl,
                "bridge_plus_close": close_syl,
                "mid_cta": mid_syl,
            },
            "placement_window": {
                "mid_cta_pct_min": 38,
                "mid_cta_pct_max": 44,
                "close_final_sec_min": 18,
                "close_final_sec_max": 24,
                "before_lingering_hook": True,
            },
            "cta_plan": {
                "bridge": "",
                "close": close_text,
                "mid_cta": mid_text,
            },
        }

    errs = validate_cta_selection(selection)
    if errs:
        raise ValueError(f"Selected CTA failed validation: {errs}")

    selection["assigned_at"] = datetime.now(timezone.utc).isoformat()
    entries.append(selection)
    if persist and ledger_path is not None and ledger_state is None:
        save_ledger(ledger, ledger_path)

    return dict(selection)


__all__ = [
    "CTA_CATEGORIES",
    "DEFAULT_LEDGER_PATH",
    "DEFAULT_MIN_GAP",
    "LONG_CLOSE_MAX_SYLLABLES",
    "LONG_CLOSE_MIN_SYLLABLES",
    "LONG_CLOSE_VARIANTS",
    "LONG_MID_MAX_SYLLABLES",
    "LONG_MID_MIN_SYLLABLES",
    "LONG_MID_VARIANTS",
    "SHORT_PAIR_VARIANTS",
    "LongCloseVariant",
    "LongMidVariant",
    "ShortPairVariant",
    "load_ledger",
    "resolve_channel_name",
    "save_ledger",
    "select_cta",
    "validate_cta_selection",
    "validate_variant_bank",
]
