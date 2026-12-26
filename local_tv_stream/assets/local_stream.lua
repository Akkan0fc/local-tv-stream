-- Cross-platform mpv script to launch Local TV Stream for the current video.
-- Keybinding: Alt+s   (or run: script-message local-stream)
-- Optional config: script-opts/local_stream.conf
--   command=/path/to/python_or_tvstream
--   extra_args=-m local_tv_stream

local mp = require("mp")
local options = require("mp.options")
local utils = require("mp.utils")

local opts = {
    command = "local-tv-stream",
    extra_args = "",
}
options.read_options(opts, "local_stream")

local is_windows = package.config:sub(1, 1) == "\\"

local function is_absolute_path(p)
    if is_windows then
        return p:match("^[a-zA-Z]:[\\/]") ~= nil or p:match("^\\\\") ~= nil
    end
    return p:sub(1, 1) == "/"
end

local function build_args(video_path)
    local args = { opts.command }
    if opts.extra_args and opts.extra_args ~= "" then
        for token in opts.extra_args:gmatch("%S+") do
            table.insert(args, token)
        end
    end
    table.insert(args, video_path)
    return args
end

local function stream_current()
    local path = mp.get_property("path")
    if not path or path == "" then
        mp.osd_message("No video loaded to stream", 2)
        return
    end
    if path:match("^[a-zA-Z][a-zA-Z0-9+.-]*://") then
        mp.osd_message("Cannot local-stream a remote URL", 2.5)
        return
    end

    local full_path = path
    if not is_absolute_path(path) then
        local wd = mp.get_property("working-directory") or ""
        if wd ~= "" then
            full_path = utils.join_path(wd, path)
        end
    end

    mp.osd_message("Starting Local TV Stream...", 2.5)
    mp.command_native_async({
        name = "subprocess",
        playback_only = false,
        detach = true,
        args = build_args(full_path),
    }, function(success, _, err)
        if not success then
            mp.osd_message("Stream launch failed: " .. tostring(err), 3)
        end
    end)
end

mp.add_key_binding("Alt+s", "local-stream", stream_current)
mp.register_script_message("local-stream", stream_current)
