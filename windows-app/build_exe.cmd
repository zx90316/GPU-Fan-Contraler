pyinstaller -n "GPU_Fan_Controller" --windowed --icon=NONE --hidden-import=pystray --hidden-import=PIL --hidden-import=bleak --hidden-import=customtkinter main.py
