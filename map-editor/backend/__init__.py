# Windows: hide the console window of every helper program (dotnet, retoc, the mesh export tool, tasklist, powershell).
# The app starts the backend without a console (windowsHide); Windows then opens a NEW black console window for each console program it
# starts, so they flashed up while models loaded and during builds (2026-12-09 Windows check). CREATE_NO_WINDOW keeps them hidden;
# GUI programs (Explorer, the folder picker dialog) still show. A call that sets its own creationflags keeps them. Mac / Linux: nothing changes.
import os as _os
if _os.name == 'nt':
    import subprocess as _sp
    _NO_WINDOW = getattr(_sp, 'CREATE_NO_WINDOW', 0x08000000)
    _popen_init = _sp.Popen.__init__

    def _hidden_init(self, *args, **kwargs):
        if not kwargs.get('creationflags'):
            kwargs['creationflags'] = _NO_WINDOW
        _popen_init(self, *args, **kwargs)

    if not getattr(_sp.Popen, '_p4_hidden', False):
        _sp.Popen.__init__ = _hidden_init
        _sp.Popen._p4_hidden = True
