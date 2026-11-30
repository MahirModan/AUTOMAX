# FFmpeg / FFprobe requirement for AutoPost MediaInfo

AutoPost now uses the same FFprobe-based stream analysis as the `/mediainfo` button.
The server/container running the bot must have both `ffmpeg` and `ffprobe` installed
and available on `PATH`.

Ubuntu / Debian:
```bash
sudo apt update
sudo apt install -y ffmpeg
ffprobe -version
```

No Python package can replace the system FFmpeg binaries. If FFprobe is missing,
AutoPost will still post the regular title/buttons, but stream metadata may be absent.
