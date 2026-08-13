#!/usr/bin/env bash
# =============================================================================
# 一致性检查 32 位 exe 构建脚本（唯一入口）
#
# 环境：
#   Linux 主机 + wine8 WoW64 前缀 ~/.wine8xp（/opt/kylin-wine/wine8）
#   Windows 侧 Python 3.7（C:\Python37）：PyInstaller 5.13.2 + PyQt5 5.15.9
#   正版 Win7 UCRT：C:\Python37\ucrt\*.dll（24 个，win7 安全）
#
# 为什么是 python37：
#   python37.dll 不导入 api-ms-win-core-path-l1-1-0.dll、无 GetSystemTimePreciseAsFileTime
#   （python39/310 都导入 path dll，Win7 无此 apiset，必须额外打补丁）。
#
# 为什么打包正版 UCRT：
#   wine 自带的 ucrtbase.dll 是 Win10 版，静态导入 GetSystemTimePreciseAsFileTime（Win8+），
#   Win7 上加载即报“无法定位程序输入点”。正版 C:\Python37\ucrt 无此依赖。
#
# 用法： bash scripts/build_x86_exe.sh
# 产物： dist/一致性检查.exe 与 dist/一致性检查_x86.exe（同为 32 位）
# =============================================================================
set -euo pipefail

PROJ="$(cd "$(dirname "$0")/.." && pwd)"
BS="$HOME/.wine8xp/drive_c/build_src"
WINE=/opt/kylin-wine/wine8/bin/kylin-wine
WINEPREFIX="$HOME/.wine8xp"
export WINEPREFIX

PYEXE='C:\Python37\python.exe'
PYI='C:\Python37\Scripts\pyinstaller.exe'
UCRT_GLOB='C:\\Python37\\ucrt\\*.dll'
UCRT_HOST="$HOME/.wine8xp/drive_c/Python37/ucrt"
DIST_PROJ="$PROJ/dist"

LINUX_PY="$HOME/miniconda3/envs/swift/bin/python"

log() { printf '[build] %s\n' "$*"; }
die() { printf '[build] FATAL: %s\n' "$*" >&2; exit 1; }

# ---- 前置检查 --------------------------------------------------------------
[ -x "$WINE" ] || die "wine 不存在: $WINE"
[ -d "$UCRT_HOST" ] || die "正版 UCRT 目录缺失: $UCRT_HOST"
[ -f "$HOME/.wine8xp/drive_c/Python37/python.exe" ] || die "Python37 缺失"
[ -f "$HOME/.wine8xp/drive_c/Python37/Scripts/pyinstaller.exe" ] || die "PyInstaller(37) 缺失"
[ -d "$BS/testdata" ] || die "build_src/testdata 缺失（a.docx/b.docx/claims.doc/sample.wps），从 ~/.wine/drive_c/build_src/testdata 恢复"
[ -f "$BS/smoke_test.py" ] && rm -f "$BS/smoke_test.py"
[ -d "$BS/dist" ] && rm -rf "$BS/dist"
[ -d "$BS/build" ] && rm -rf "$BS/build"

log "1/6 同步最新代码到 $BS"
rm -rf "$BS/src" "$BS/qt"
rsync -a --exclude '__pycache__' \
  "$PROJ/consistency_app.py" "$PROJ/qt" "$PROJ/src" "$BS/"
[ -f "$BS/src/consistency/engine.py" ] || die "代码同步失败"

log "2/6 生成中文 PDF 测试数据 + 写入 smoke_test.py 与 spec"
cat > "$BS/gen_pdf_testdata.py" <<'PYEOF'
# -*- coding: utf-8 -*-
import os
import sys
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont

pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))

TITLE = u'一种参数检测装置及其方法'
PAGE1 = [
    TITLE,   # 页眉（两页同 y 带 → 提取去重仅保留 1 次）
    u'摘要',
    u'本发明公开了一种参数检测装置及其方法。',
    u'[0001] 本发明涉及检测技术领域，尤其涉及一种参数检测装置。',
    u'[0002] 背景技术：现有装置检测精度不足，亟待改进。',
    u'[0003] 发明内容：本发明提供一种装置，能够提高检测精度。',
    u'权利要求书',
    u'权利要求 1. 一种参数检测装置，其特征在于，包括：采集模块与处理模块。',
    u'权利要求 2. 根据权利要求 1 所述的装置，其特征在于，所述采集模块用于采集信号。',
]
PAGE2 = [
    TITLE,   # 页眉（重复 → 应被去重）
    u'说明书',
    u'[0001] 本发明涉及检测技术领域，尤其涉及一种参数检测装置。',
    u'[0002] 背景技术：现有装置检测精度不足，亟待改进。',
]
# 干净参照（等价 docx 侧）：页眉仅 1 次，无页码
REF_TEXT = u'\n'.join(PAGE1 + PAGE2[1:])

pdf_path, txt_path = sys.argv[1], sys.argv[2]
c = canvas.Canvas(pdf_path, pagesize=A4)


def draw_page(lines, footer):
    # showPage() 会重置字体状态，必须在每页重新 setFont
    c.setFont('STSong-Light', 12)
    y = 790
    for line in lines:
        c.drawString(60, y, line)
        y -= 18
    c.drawString(60, 30, footer)   # 页脚页码
    c.showPage()


draw_page(PAGE1, '1')
draw_page(PAGE2, '2')
c.save()
with open(txt_path, 'wb') as f:
    f.write(REF_TEXT.encode('utf-8'))
print('PDF_TESTDATA_OK', os.path.exists(pdf_path))
PYEOF
"$LINUX_PY" "$BS/gen_pdf_testdata.py" "$BS/testdata/c.pdf" "$BS/testdata/c.txt" 2>&1 | grep -E 'PDF_TESTDATA_OK|Traceback' || die "生成 PDF 测试数据失败"
rm -f "$BS/gen_pdf_testdata.py"

cat > "$BS/smoke_test.py" <<'PYEOF'
# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.consistency.engine import run_consistency_check  # noqa: E402
from src.parser.base_parser import BaseParser  # noqa: E402

a = r"C:\build_src\testdata\a.docx"
b = r"C:\build_src\testdata\b.docx"
rep = run_consistency_check(a, b)
print("sections:", sorted(rep.sections))
print("total_diffs:", rep.total_diffs)
print("warnings:", rep.warnings)
for name in ("abstract", "claims", "description"):
    sd = rep.sections.get(name)
    if sd:
        kinds = {}
        for bl in sd.blocks:
            kinds[bl.kind] = kinds.get(bl.kind, 0) + 1
        print(name, "->", kinds)

bt = BaseParser.extract_text(b, ".docx")
print("QI_PRESENT" if "且" in bt else "QI_MISSING")

wps = r"C:\build_src\testdata\sample.wps"
doc = r"C:\build_src\testdata\claims.doc"
if os.path.exists(wps):
    t = BaseParser.extract_text(wps, ".wps")
    cjk = sum(1 for c in t if "\u4e00" <= c <= "\u9fff")
    print("wps chars:", len(t), "cjk:", cjk)
if os.path.exists(doc):
    t = BaseParser.extract_text(doc, ".doc")
    cjk = sum(1 for c in t if "\u4e00" <= c <= "\u9fff")
    print("doc chars:", len(t), "cjk:", cjk)

pdf = r"C:\build_src\testdata\c.pdf"
txt = r"C:\build_src\testdata\c.txt"
if os.path.exists(pdf) and os.path.exists(txt):
    rep = run_consistency_check(pdf, txt)
    print("pdf total_diffs:", rep.total_diffs, "warnings:", rep.warnings)
    pt = BaseParser.extract_text(pdf, ".pdf")
    cjk = sum(1 for c in pt if "\u4e00" <= c <= "\u9fff")
    print("pdf chars:", len(pt), "cjk:", cjk)
print("SMOKE_OK")
PYEOF

cat > "$BS/ConsistencyCheck.spec" <<PYEOF
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = []
datas += collect_data_files('docx')

a = Analysis(
    ['consistency_app.py'],
    pathex=[],
    binaries=[('$UCRT_GLOB', '.')],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['fitz', 'PyQt5.QtDBus'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=None)
exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [],
    name='ConsistencyCheck',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    upx_exclude=[], runtime_tmpdir=None, console=False,
    disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
PYEOF

cat > "$BS/SmokeCheck.spec" <<PYEOF
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = []
datas += collect_data_files('docx')

a = Analysis(
    ['smoke_test.py'],
    pathex=[],
    binaries=[('$UCRT_GLOB', '.')],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['fitz', 'PyQt5.QtDBus'],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=None)
exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [],
    name='SmokeCheck',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    upx_exclude=[], runtime_tmpdir=None, console=True,
    disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
PYEOF

# 注意：wine 下 stdout 重定向到文件会触发 init_sys_streams 失败，必须用管道/命令替换。

log "3/6 构建 SmokeCheck.exe（先行验证 python37 + 正版 UCRT 打包栈）"
( cd "$BS" && timeout 900 "$WINE" $PYI --noconfirm --clean --distpath C:\\build_src\\dist --workpath C:\\build_src\\build SmokeCheck.spec 2>&1 | tee /tmp/opencode/smoke_build.log ) | grep -E 'completed successfully|Error|WARNING: The ' || true
[ -f "$BS/dist/SmokeCheck.exe" ] || die "SmokeCheck.exe 构建失败"

log "4/6 运行 SmokeCheck.exe 验证算法"
SMOKE_OUT="$(timeout 900 "$WINE" 'C:\build_src\dist\SmokeCheck.exe' 2>&1 || true)"
echo "$SMOKE_OUT" | grep -vE 'dbind|AT-SPI|wineusb|^$' | tail -15
echo "$SMOKE_OUT" | grep -q 'SMOKE_OK' || die "SmokeCheck 未输出 SMOKE_OK"
echo "$SMOKE_OUT" | grep -q 'QI_PRESENT' || die "且 连词缺失（QI_MISSING）"
echo "$SMOKE_OUT" | grep -qE 'total_diffs: 1' || die "total_diffs 不为 1"
echo "$SMOKE_OUT" | grep -qE 'pdf total_diffs: 0' || die "PDF 比对 total_diffs 不为 0"
echo "$SMOKE_OUT" | grep -qE 'pdf chars: .*cjk: [1-9][0-9]*' || die "PDF 提取无中文（cjk==0）"

log "5/6 构建 ConsistencyCheck.exe（正式 32 位产物）"
( cd "$BS" && timeout 900 "$WINE" $PYI --noconfirm --clean --distpath C:\\build_src\\dist --workpath C:\\build_src\\build ConsistencyCheck.spec 2>&1 | tee /tmp/opencode/main_build.log ) | grep -E 'completed successfully|Error' || true
[ -f "$BS/dist/ConsistencyCheck.exe" ] || die "ConsistencyCheck.exe 构建失败"

log "6/6 验证闸门：PE 架构 + 内嵌 dll md5 + 拷贝 dist"
"$LINUX_PY" "$PROJ/scripts/verify_exe.py" \
  "$BS/dist/ConsistencyCheck.exe" "$UCRT_HOST" || die "验证闸门未通过"

mkdir -p "$DIST_PROJ"
cp -f "$BS/dist/ConsistencyCheck.exe" "$DIST_PROJ/一致性检查.exe"
cp -f "$BS/dist/ConsistencyCheck.exe" "$DIST_PROJ/一致性检查_x86.exe"
chmod 644 "$DIST_PROJ/一致性检查.exe" "$DIST_PROJ/一致性检查_x86.exe"

ls -la "$DIST_PROJ/一致性检查.exe" "$DIST_PROJ/一致性检查_x86.exe"
log "完成：32 位 exe 已输出到 dist/（可交付 Win7）"
