#!/bin/sh
# Runs before every start of the service (install.sh copies it to /usr/local/lib/vista/, so an
# update can never replace it). If a freshly installed update keeps failing to start, or was cut
# off half way, this puts the previous version back.   usage: update_guard.sh <install folder>
DIR="$1"
U="$DIR/.update"
[ -n "$DIR" ] || exit 0

# A version from before 1.3.0 does not know how to take the display over from the power-on
# animation, so if that is what is about to start, stop the animation for it.
free_display() {
    [ -e "$DIR/vista/splash.py" ] || /usr/bin/python3 -I -S -B /usr/local/lib/vista/boot_splash.py --stop
}
trap 'free_display 2>/dev/null; exit 0' EXIT

[ -d "$U" ] || exit 0

restore() {
    [ -d "$U/previous/vista" ] || return 0
    for item in vista tools README.md install.sh VERSION; do     # keep in step with vista/update.py
        if [ -e "$U/previous/$item" ]; then
            rm -rf "$DIR/$item"
            mv "$U/previous/$item" "$DIR/$item"
        fi
    done
    rm -f "$U/pending" "$U/starts"
    echo "$1" > "$U/failed"
    echo "vista update guard: $1"
}

if [ -f "$U/pending" ]; then
    n=$(cat "$U/starts" 2>/dev/null || echo 0)
    n=$((n + 1))
    echo "$n" > "$U/starts"
    if [ "$n" -gt 3 ]; then
        restore "The update would not start. The previous version is back."
    fi
elif [ ! -f "$DIR/vista/__main__.py" ]; then
    restore "The update was interrupted. The previous version is back."
fi
exit 0
