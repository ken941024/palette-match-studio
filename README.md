# Palette Match Studio

用調色刀混合顏料，挑戰調出同目標色一樣嘅顏色，或者用自由混色模式建立自己嘅色票簿。配色挑戰可以用色碼或色彩選擇器自訂目標色。原版 Colormixing 同 Colormatching 由 AOI 創作。[原作](https://colormixing.aoidevlab.workers.dev/match/)

## GitHub Pages

[玩配色挑戰](https://ken941024.github.io/palette-match-studio/match/) · [玩自由混色](https://ken941024.github.io/palette-match-studio/)

網頁原始檔放喺 `main` 分支嘅 `docs/`。GitHub Pages 由 `gh-pages` 分支根目錄發佈。更新遊戲時，將 `docs/` 入面嘅網頁同步到 `gh-pages` 根目錄。

靜態版會將色票簿、個人配色成績同喜好儲存在當前瀏覽器。

## 本機完整版本

安裝 Python 3.8 或以上，喺專案根目錄執行以下指令。

```sh
python3 server.py --host 127.0.0.1
```

開啟 [自由混色](http://127.0.0.1:3000/) 或 [配色挑戰](http://127.0.0.1:3000/match/)。完整版本提供呢個伺服器自己嘅排行榜同聯絡表格，投票、分數同留言會儲存喺本機 SQLite 檔案 `colormixing.sqlite3`。
