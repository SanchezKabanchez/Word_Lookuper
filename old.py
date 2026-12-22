p="word_lookup_platform.py"; s=open(p,encoding="utf-8").read()
a="    _restore_foreground(hwnd)\n    window.destroy()\n    if hwnd and _foreground_window() != hwnd:\n        _restore_foreground(hwnd)\n"
assert a in s
s=s.replace(a,"    window.destroy()\n    _restore_foreground(hwnd)\n").replace("        if _is_minimized(hwnd):","        if False:")
open(p,"w",encoding="utf-8").write(s)
