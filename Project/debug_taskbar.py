from pywinauto import Desktop

def dump_taskbar():
    try:
        desktop = Desktop(backend="uia")
        targets = desktop.windows(class_name_re="Shell_TrayWnd|Shell_SecondaryTrayWnd")
        print(f"Found {len(targets)} taskbar windows.")
        
        for i, window in enumerate(targets):
            print(f"Taskbar {i}: {window.window_text()} ({window.class_name()})")
            for elem in window.descendants():
                try:
                    txt = elem.window_text()
                    # Just print if it has text, to find the Chrome icon
                    if txt:
                        print(f"  - '{txt}'")
                except:
                    continue
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    dump_taskbar()
