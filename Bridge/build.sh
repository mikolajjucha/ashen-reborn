set -eu
cd "$(dirname "$0")"
printf 'LIBRARY KERNEL32.dll\nEXPORTS\nGetTickCount@0\nReadProcessMemory@20\nGetEnvironmentVariableA@12\nCreateFileA@28\nWriteFile@20\nCloseHandle@4\nGetModuleHandleA@4\n' > kernel.def
printf 'GetProcAddress@8\nGetCurrentThreadId@0\n' >> kernel.def
printf 'LIBRARY WS2_32.dll\nEXPORTS\nWSAStartup@8\nWSACleanup@0\nsocket@12\nclosesocket@4\nsendto@24\nbind@12\nrecvfrom@24\nioctlsocket@12\n' > sock.def
for i in kernel sock;do llvm-dlltool -m i386 -k -d $i.def -l $i.lib;done
# RB_ANIM=1 adds the live animation stream (AN01, Docs/ANIMACJA.md).
clang-cl /nologo /std:c++17 --target=i686-pc-windows-msvc /c /GS- /GR- /O2 /Zl "/DASHEN_ANIM=${RB_ANIM:-0}" bridge.cpp
lld-link /dll /nodefaultlib /noentry /machine:x86 /out:bridge.dll bridge.obj kernel.lib sock.lib
