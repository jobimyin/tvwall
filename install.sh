#!/usr/bin/env bash
# tvwall 安裝程式：檢查依賴、下載 yt-dlp、建立捷徑。不需要 sudo。
#   ./install.sh              安裝或更新
#   ./install.sh --uninstall  移除捷徑（保留設定與專案資料夾）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
MENU_FILE="$APPS/local.tvwall.desktop"
DESKTOP_FILE="$DESKTOP/tvwall.desktop"

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in zh*) ZH=1 ;; *) ZH=0 ;; esac
say() { if [ "$ZH" = 1 ]; then echo "$1"; else echo "$2"; fi; }
die() { say "✗ $1" "✗ $2" >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
    rm -f "$MENU_FILE" "$DESKTOP_FILE"
    say "已移除捷徑。設定保留在 ~/.config/tvwall，專案資料夾可自行刪除。" \
        "Shortcuts removed. Settings remain in ~/.config/tvwall; delete the project folder yourself."
    exit 0
fi

# --- 系統套件 ---
missing=()
for cmd in mpv curl unzip python3; do
    command -v "$cmd" >/dev/null || missing+=("$cmd")
done
if command -v python3 >/dev/null; then
    has_gi() { python3 -c "import gi; gi.require_version('$1', '$2')" 2>/dev/null; }
    python3 -c "import gi" 2>/dev/null || missing+=(python3-gi)
    has_gi Gtk 3.0 || missing+=(gir1.2-gtk-3.0)
    has_gi XApp 1.0 || missing+=(gir1.2-xapp-1.0)
fi
if [ ${#missing[@]} -gt 0 ]; then
    die "缺少套件，請先執行後再重跑本程式：sudo apt install ${missing[*]}" \
        "Missing packages. Run this, then try again: sudo apt install ${missing[*]}"
fi

if [ "${XDG_SESSION_TYPE:-x11}" != "x11" ] || [[ "${XDG_CURRENT_DESKTOP:-}" != *Cinnamon* ]]; then
    say "⚠ 只在 Cinnamon + X11 測試過，你的環境可能無法正常顯示。" \
        "⚠ Only tested on Cinnamon + X11; it may not display correctly here."
fi

case "$(uname -m)" in
    x86_64) YTDLP=yt-dlp_linux; DENO=deno-x86_64-unknown-linux-gnu.zip ;;
    aarch64) YTDLP=yt-dlp_linux_aarch64; DENO=deno-aarch64-unknown-linux-gnu.zip ;;
    *) die "不支援的處理器架構：$(uname -m)" "Unsupported architecture: $(uname -m)" ;;
esac

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$ROOT/bin"

verify() { # 檔案 預期的 sha256
    [ -n "$2" ] && echo "$2  $1" | sha256sum -c --status ||
        die "下載的檔案驗證失敗：$(basename "$1")" "Checksum mismatch: $(basename "$1")"
}

# --- yt-dlp ---
say "下載最新版 yt-dlp…" "Downloading the latest yt-dlp…"
URL=https://github.com/yt-dlp/yt-dlp/releases/latest/download
curl -fsSL -o "$TMP/$YTDLP" "$URL/$YTDLP"
curl -fsSL -o "$TMP/sums" "$URL/SHA2-256SUMS"
verify "$TMP/$YTDLP" "$(awk -v f="$YTDLP" '$2 == f {print $1}' "$TMP/sums")"
install -m 755 "$TMP/$YTDLP" "$ROOT/bin/yt-dlp"

# --- JS 執行環境（yt-dlp 需要 Node 22+ 或 Deno）---
node_ok() {
    local major
    major="$("$1" --version 2>/dev/null | sed -nE 's/^v([0-9]+).*/\1/p')"
    [ -n "$major" ] && [ "$major" -ge 22 ]
}
NODE="$(command -v node || true)"
if [ -x "$ROOT/bin/deno" ]; then
    :
elif [ -n "$NODE" ] && node_ok "$NODE"; then
    # 記下實際位置：從桌面啟動時 PATH 不一定找得到 nvm 等方式安裝的 node
    ln -sfn "$(readlink -f "$NODE")" "$ROOT/bin/node"
else
    say "沒有 Node 22 以上版本，改下載 Deno 到專案內…" "No Node 22+, downloading Deno into the project…"
    rm -f "$ROOT/bin/node"
    URL=https://github.com/denoland/deno/releases/latest/download
    curl -fsSL -o "$TMP/$DENO" "$URL/$DENO"
    verify "$TMP/$DENO" "$(curl -fsSL "$URL/$DENO.sha256sum" | grep -oE '^[0-9a-f]{64}')"
    unzip -qo "$TMP/$DENO" deno -d "$TMP"
    install -m 755 "$TMP/deno" "$ROOT/bin/deno"
fi

# --- 捷徑 ---
mkdir -p "$APPS"
cat >"$TMP/tvwall.desktop" <<DESKTOP_ENTRY
[Desktop Entry]
Type=Application
Name=tvwall
Comment=Play YouTube videos or live streams as your wallpaper
Comment[zh_TW]=把 YouTube 影片或直播當桌布
Comment[ja]=YouTube の動画やライブ配信を壁紙にする
Exec="$ROOT/tvwall.py"
Icon=$ROOT/icons/tvwall.svg
Terminal=false
StartupNotify=false
Categories=AudioVideo;Video;
DESKTOP_ENTRY
install -m 644 "$TMP/tvwall.desktop" "$MENU_FILE"
[ -d "$DESKTOP" ] && install -m 755 "$TMP/tvwall.desktop" "$DESKTOP_FILE"
chmod +x "$ROOT/tvwall.py"

say "✓ 安裝完成，點兩下桌面的 tvwall 就能啟動。搬動資料夾後請重跑一次本程式。" \
    "✓ Done. Double-click tvwall on your desktop to start. Re-run this script if you move the folder."
