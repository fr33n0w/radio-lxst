#!/bin/sh
# Puts radio-lxst in the Linux applications menu (Mint, Ubuntu, Debian...): sh linux-menu.sh
# sh linux-menu.sh remove   takes it away. Run it again if you move the folder.
# venv fix by Ant9000 (https://github.com/ant9000)
D="$(cd "$(dirname "$0")" && pwd)"
F="$HOME/.local/share/applications/radio-lxst.desktop"
if [ "$1" = "remove" ]; then
    rm -f "$F" && echo "radio-lxst removed from the menu"
    exit 0
fi
if [ -x "$D/radio-lxst" ]; then
    EXEC="\"$D/radio-lxst\""
else
    EXEC="\"$(command -v python3)\" \"$D/radio_lxst_app.py\""  # venv python too
fi
mkdir -p "$(dirname "$F")"
cat > "$F" <<EOF
[Desktop Entry]
Type=Application
Name=radio-lxst
Comment=Radio stations over Reticulum
Exec=$EXEC
Path=$D
Icon=$D/icons/launcher-256.png
Categories=AudioVideo;Audio;Network;
Terminal=false
EOF
chmod +x "$F"
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$F")" 2>/dev/null
echo "radio-lxst is in the menu ($F)"
