# tvwall

[English](README.en.md)

把 YouTube 影片或直播當成 Linux 桌布播放，桌面圖示照常使用。

> 個人自用專案，歡迎拿去用，但不保證維護或更新。

## 需求

- Linux Mint + Cinnamon（X11）。只在 Linux Mint 22／Cinnamon 6.2／單螢幕測試過，其他桌面環境或 Wayland 不保證能用。
- `mpv`、`curl`、`unzip`、Python 3 的 GTK 3 與 XApp 套件。缺少時安裝程式會告訴你要裝什麼。

yt-dlp 會自動下載到專案的 `bin/`；沒有 Node 22 以上版本時，也會下載 Deno。

## 安裝

```bash
git clone https://github.com/jobimyin/tvwall.git
cd tvwall
./install.sh
```

移除捷徑：`./install.sh --uninstall`

## 使用

點兩下桌面的 **tvwall** 啟動，右下角會出現小電視圖示：

- **左鍵**：開關聲音（橘色有聲、灰色靜音）
- **右鍵**：播放剪貼簿網址、我的最愛、最近播放、暫停、切換語言、關閉

第一次使用：複製 YouTube 網址 → 右鍵 →「播放剪貼簿網址」。

tvwall 不會更改系統桌布設定，關閉後就回到原本的桌布。

也可以用指令操作，方便設定快捷鍵：

```bash
./tvwall.py <YouTube 網址>
./tvwall.py mute     # 開關聲音
./tvwall.py pause    # 暫停／繼續
./tvwall.py fav      # 加入／移出我的最愛
./tvwall.py status
./tvwall.py quit
```

設定、最近播放與我的最愛存在 `~/.config/tvwall/config.json`，換電腦時可自行複製。

## 影片突然不能播？

通常是 YouTube 改了規則，更新 yt-dlp 即可：重跑 `./install.sh`，再重新啟動 tvwall。

## 新增語系

複製 `locales/en.json`，改成語系代碼的檔名（例如 `ko.json`）並翻譯內容，重新啟動就會出現在選單。

## 聲明

本專案與 YouTube、Google 無關，也不包含或散布任何影片內容。使用者須自行遵守 YouTube 服務條款與著作權規定。

## 授權

[MIT](LICENSE)
