"""Dịch tên tiến trình sang tên người thường đọc được.

Đây là phần cốt lõi khiến app này khác htop: end user không cần biết
`kworker/u32:3` hay `systemd-resolved` là cái gì. Không nhận ra thì
vẫn phải trả về thứ gì đó đọc được, không bao giờ trả chuỗi rỗng.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Nhóm hạ tầng của hệ điều hành — gộp chung, người dùng không cần quan tâm từng cái
_KERNEL_PATTERNS = (
    re.compile(r"^kworker/"),
    re.compile(r"^ksoftirqd/"),
    re.compile(r"^migration/"),
    re.compile(r"^rcu_"),
    re.compile(r"^irq/"),
    re.compile(r"^kcompactd"),
    re.compile(r"^khugepaged"),
    re.compile(r"^kswapd"),
)

SYSTEM_GROUP = "Hệ điều hành"


@dataclass(frozen=True)
class AppIdentity:
    """Danh tính hiển thị của một app."""

    name: str      # tên hiển thị, vd "Google Chrome"
    role: str      # làm gì, vd "trình duyệt web"
    icon: str      # emoji cho dashboard
    is_system: bool = False


# Khớp theo tên tiến trình. Key viết thường, so bằng "chứa" theo thứ tự dài trước.
_CATALOG: dict[str, AppIdentity] = {
    # Trình duyệt
    "chrome": AppIdentity("Google Chrome", "trình duyệt web", "🌐"),
    "chromium": AppIdentity("Chromium", "trình duyệt web", "🌐"),
    "firefox": AppIdentity("Firefox", "trình duyệt web", "🦊"),
    "brave": AppIdentity("Brave", "trình duyệt web", "🦁"),
    "msedge": AppIdentity("Microsoft Edge", "trình duyệt web", "🌐"),
    # Lập trình
    "code": AppIdentity("VS Code", "trình soạn thảo code", "📝"),
    "cursor": AppIdentity("Cursor", "trình soạn thảo code", "📝"),
    "idea": AppIdentity("IntelliJ IDEA", "môi trường lập trình Java", "💡"),
    "pycharm": AppIdentity("PyCharm", "môi trường lập trình Python", "🐍"),
    "webstorm": AppIdentity("WebStorm", "môi trường lập trình web", "🌊"),
    "datagrip": AppIdentity("DataGrip", "công cụ quản trị CSDL", "🗄️"),
    "node": AppIdentity("Node.js", "chương trình JavaScript đang chạy", "🟩"),
    "python": AppIdentity("Python", "chương trình Python đang chạy", "🐍"),
    "java": AppIdentity("Java", "chương trình Java đang chạy", "☕"),
    "claude": AppIdentity("Claude Code", "trợ lý lập trình AI", "🤖"),
    "git": AppIdentity("Git", "quản lý mã nguồn", "🔀"),
    # Cơ sở dữ liệu & hạ tầng
    "postgres": AppIdentity("PostgreSQL", "cơ sở dữ liệu", "🐘"),
    "mysqld": AppIdentity("MySQL", "cơ sở dữ liệu", "🐬"),
    "mongod": AppIdentity("MongoDB", "cơ sở dữ liệu", "🍃"),
    "redis": AppIdentity("Redis", "bộ nhớ đệm", "⚡"),
    "docker": AppIdentity("Docker", "chạy container", "🐳"),
    "containerd": AppIdentity("Docker", "chạy container", "🐳"),
    "nginx": AppIdentity("Nginx", "máy chủ web", "🌍"),
    "elasticsearch": AppIdentity("Elasticsearch", "công cụ tìm kiếm", "🔍"),
    # Ứng dụng thường ngày
    "slack": AppIdentity("Slack", "chat công việc", "💬"),
    "teams": AppIdentity("Microsoft Teams", "chat công việc", "💼"),
    "zalo": AppIdentity("Zalo", "nhắn tin", "💙"),
    "telegram": AppIdentity("Telegram", "nhắn tin", "✈️"),
    "discord": AppIdentity("Discord", "chat cộng đồng", "🎮"),
    "zoom": AppIdentity("Zoom", "họp trực tuyến", "📹"),
    "spotify": AppIdentity("Spotify", "nghe nhạc", "🎵"),
    "obs": AppIdentity("OBS Studio", "quay/phát màn hình", "🎬"),
    "blender": AppIdentity("Blender", "dựng hình 3D", "🎨"),
    "gimp": AppIdentity("GIMP", "chỉnh sửa ảnh", "🖼️"),
    "libreoffice": AppIdentity("LibreOffice", "soạn thảo văn phòng", "📄"),
    "thunderbird": AppIdentity("Thunderbird", "email", "📧"),
    # Tiện ích desktop
    "nautilus": AppIdentity("Trình quản lý tệp", "duyệt thư mục", "📁"),
    "jetbrains-toolbox": AppIdentity("JetBrains Toolbox", "trình cài đặt IDE", "🧰"),
    "terminal": AppIdentity("Terminal", "cửa sổ dòng lệnh", "⌨️"),
    "konsole": AppIdentity("Terminal", "cửa sổ dòng lệnh", "⌨️"),
    "warp": AppIdentity("Warp", "cửa sổ dòng lệnh", "⌨️"),
    "evince": AppIdentity("Trình đọc PDF", "xem tài liệu", "📕"),
    "vlc": AppIdentity("VLC", "xem phim/nghe nhạc", "🎞️"),
    "anydesk": AppIdentity("AnyDesk", "điều khiển máy từ xa", "🖱️"),
    "postman": AppIdentity("Postman", "thử API", "📮"),
    "insomnia": AppIdentity("Insomnia", "thử API", "😴"),
    "dbeaver": AppIdentity("DBeaver", "công cụ quản trị CSDL", "🗄️"),
    # Nền hệ thống
    "gnome-shell": AppIdentity("Giao diện GNOME", "giao diện desktop", "🖥️", True),
    "Xorg": AppIdentity("Máy chủ đồ hoạ", "hiển thị màn hình", "🖥️", True),
    "systemd": AppIdentity("systemd", "quản lý dịch vụ hệ thống", "⚙️", True),
    "gjs": AppIdentity("Tiện ích GNOME", "tiện ích mở rộng desktop", "🧩", True),
    "tracker": AppIdentity("Lập chỉ mục tệp", "quét tệp nền", "🗂️", True),
    "packagekit": AppIdentity("Trình cập nhật gói", "cập nhật phần mềm", "📦", True),
    "snapd": AppIdentity("Snap", "quản lý ứng dụng Snap", "📦", True),
    "cloudflared": AppIdentity("Cloudflare Tunnel", "kết nối ra ngoài", "☁️", True),
}

# Duyệt key dài trước để "chromium" không bị "chrome" nuốt mất
_SORTED_KEYS = sorted(_CATALOG, key=len, reverse=True)


def identify(process_name: str, cmdline: str = "") -> AppIdentity:
    """Trả danh tính hiển thị của một tiến trình. Luôn trả về thứ đọc được."""
    raw = (process_name or "").strip()
    if not raw:
        return AppIdentity("Tiến trình không rõ tên", "không xác định", "❓", True)

    lowered = raw.lower()

    if any(pattern.match(raw) for pattern in _KERNEL_PATTERNS):
        return AppIdentity(SYSTEM_GROUP, "tác vụ nền của nhân Linux", "⚙️", True)

    for key in _SORTED_KEYS:
        if key.lower() in lowered:
            identity = _CATALOG[key]
            # node/python/java quá chung chung — moi tên script từ dòng lệnh cho cụ thể
            if key in {"node", "python", "java"} and cmdline:
                script = _guess_script_name(cmdline)
                if script:
                    return AppIdentity(
                        f"{identity.name} · {script}", identity.role, identity.icon
                    )
            return identity

    # Không có trong danh mục: viết hoa chữ đầu cho đỡ giống ngôn ngữ máy
    return AppIdentity(raw[:1].upper() + raw[1:], "ứng dụng khác", "📦")


def _guess_script_name(cmdline: str) -> str:
    """Moi tên file script từ dòng lệnh: '/usr/bin/python3 -m src.cli' -> 'src.cli'."""
    tokens = cmdline.split()
    for index, token in enumerate(tokens[1:], start=1):
        if token == "-m" and index + 1 < len(tokens):
            return tokens[index + 1]
        if token.startswith("-"):
            continue
        if any(token.endswith(ext) for ext in (".py", ".js", ".mjs", ".ts", ".jar")):
            return token.rsplit("/", 1)[-1]
    return ""
