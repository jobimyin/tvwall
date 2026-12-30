-- 一般影片與直播都可能是 HLS，只有剛載入時的片長能區分：
-- 一般影片有長度，直播是 0（之後會變成 DVR 長度，所以必須在 hook 內同步判斷）。
mp.add_hook("on_preloaded", 50, function()
    local live = (mp.get_property_number("duration") or 0) <= 0
    mp.set_property_native("user-data/tvwall/live", live)
    local video = false
    for _, track in ipairs(mp.get_property_native("track-list")) do
        if track.type == "video" and not track.image then video = true end
    end
    mp.set_property_native("user-data/tvwall/video", video)
    -- 一般影片循環；直播斷線時由主程式重新載入
    mp.set_property("loop-file", live and "no" or "inf")
end)
