#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证 32 位 exe：PE 架构 + 内嵌 dll md5 闸门。

用法: python verify_exe.py <exe路径> <正版UCRT目录>
全部通过退出 0，否则退出 1。
"""
import hashlib
import os
import struct
import sys

from PyInstaller.archive.readers import CArchiveReader

PE_ARCH_X86 = 0x14C
BAD_PATH_DLL = "api-ms-win-core-path-l1-1-0.dll"

# Win8+ 才存在的导入：Win7 加载这些 .pyd/.dll 会报 ERROR_PROC_NOT_FOUND
# （“找不到指定的程序”）。实测来源：Rust 编译模块（cryptography>=35 的
# _rust.pyd 经 api-ms-win-core-synch-l1-2-0.dll 导入
# WaitOnAddress/WakeByAddress*（仅 Win8+，Win7 加载即失败）。
WIN8_FUNCS = {
    "WaitOnAddress", "WakeByAddressAll", "WakeByAddressSingle",
    "GetSystemTimePreciseAsFileTime",
}
WIN8_DLLS = {BAD_PATH_DLL}


def pe_machine(path):
    with open(path, "rb") as f:
        hdr = f.read(0x400)
    if hdr[:2] != b"MZ":
        return None
    e_lfanew = struct.unpack_from("<I", hdr, 0x3C)[0]
    if hdr[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
        return None
    return struct.unpack_from("<H", hdr, e_lfanew + 4)[0]


def md5_file(data):
    return hashlib.md5(data).hexdigest()


def parse_pe_imports(data):
    """解析 PE 导入表，返回 [(dll_lower, [func, ...]), ...]。

    纯 python，无外部依赖；解析失败返回空列表。
    """
    if data[:2] != b"MZ" or len(data) < 0x40:
        return []
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
        return []
    coff = e_lfanew + 4
    opt = coff + 20  # IMAGE_OPTIONAL_HEADER 起点（COFF 头 20 字节）
    n_sections = struct.unpack_from("<H", data, coff + 2)[0]
    opt_size = struct.unpack_from("<H", data, coff + 16)[0]
    if opt_size < 96:
        return []
    if struct.unpack_from("<H", data, opt)[0] != 0x10B:  # PE32
        return []
    data_dir_off = opt + 96
    n_dirs = struct.unpack_from("<I", data, opt + 92)[0]
    if n_dirs <= 1:
        return []
    imp_rva, _ = struct.unpack_from("<II", data, data_dir_off + 8)
    if not imp_rva:
        return []

    sections = []
    sec_off = opt + opt_size
    for i in range(n_sections):
        s = sec_off + i * 40
        if s + 40 > len(data):
            break
        vsize, vaddr, rawsize, rawptr = struct.unpack_from(
            "<IIII", data, s + 8)
        sections.append((vaddr, rawptr, rawsize, vsize))

    def rva2off(rva):
        for vaddr, rawptr, rawsize, vsize in sections:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return rawptr + (rva - vaddr)
        return rva if rva < data_dir_off else None

    imports = []
    base = rva2off(imp_rva)
    if base is None or base + 20 > len(data):
        return []
    for i in range(64):
        d = data[base + i * 20: base + i * 20 + 20]
        if len(d) < 20 or d == b"\x00" * 20:
            break
        oft, _, _, name_rva, ft = struct.unpack_from("<IIIII", d, 0)
        name_off = rva2off(name_rva)
        if name_off is None or name_off >= len(data):
            break
        dll = data[name_off:].split(b"\x00", 1)[0].decode("latin-1").lower()
        thunk_rva = oft or ft
        thunk_off = rva2off(thunk_rva)
        funcs = []
        if thunk_off is not None:
            for j in range(512):
                p = thunk_off + j * 4
                if p + 4 > len(data):
                    break
                t = struct.unpack_from("<I", data, p)[0]
                if t == 0:
                    break
                if not (t & 0x80000000):
                    fn_off = rva2off(t & 0x7FFFFFFF)
                    if fn_off is not None and fn_off + 2 < len(data):
                        fn = data[fn_off + 2:].split(b"\x00", 1)[0]
                        funcs.append(fn.decode("latin-1"))
        imports.append((dll, funcs))
    return imports


def main():
    exe_path, ucrt_dir = sys.argv[1], sys.argv[2]
    fails = []

    arch = pe_machine(exe_path)
    print(f"PE machine: 0x{arch:04X}" if arch else "PE machine: 无法解析")
    if arch != PE_ARCH_X86:
        fails.append(f"架构错误：期望 32 位 (0x{PE_ARCH_X86:04X})，实际 0x{arch:04X}")

    archive = CArchiveReader(exe_path)
    binaries = {name: t for name, t in archive.toc.items() if t[4] == "b"}
    print(f"内嵌二进制数: {len(binaries)}")

    bundled_md5 = {}
    win8_hits = []
    for name, t in binaries.items():
        data = archive.extract(name)
        bundled_md5[os.path.basename(name).lower()] = md5_file(data)
        if not name.lower().endswith((".pyd", ".dll", ".exe")):
            continue
        try:
            imports = parse_pe_imports(data)
        except Exception:
            imports = []
        if not imports:
            continue
        for dll, funcs in imports:
            for fn in funcs:
                if fn in WIN8_FUNCS:
                    win8_hits.append(f"{name}: {dll} -> {fn} (Win8+ API)")
            if dll in WIN8_DLLS:
                win8_hits.append(f"{name}: 导入 Win8+ apiset {dll}")

    if BAD_PATH_DLL in bundled_md5:
        fails.append(f"不应打包 {BAD_PATH_DLL}（python37 不需要；存在即坏的垫片）")

    if win8_hits:
        fails.append(f"发现 {len(win8_hits)} 个 Win8+ 导入（Win7 将报“找不到指定的程序”）：")
        for h in win8_hits:
            fails.append("  - " + h)
    else:
        print("Win8+ API 导入扫描: 0 命中（OK）")

    genuine = {}
    for fn in sorted(os.listdir(ucrt_dir)):
        if fn.lower().endswith(".dll"):
            with open(os.path.join(ucrt_dir, fn), "rb") as f:
                genuine[fn.lower()] = md5_file(f.read())
    print(f"正版 UCRT 文件数: {len(genuine)}")

    for name, md5 in sorted(genuine.items()):
        got = bundled_md5.get(name)
        if got == md5:
            print(f"  OK  {name}")
        else:
            print(f"  BAD {name}: 期望 {md5}，得到 {got or '缺失'}")
            fails.append(f"UCRT 文件不匹配: {name}")

    extra = sorted(set(bundled_md5) - set(genuine))
    print("额外打包 dll（供检查，非闸门）:")
    for n in extra:
        print(f"  {n}")

    if fails:
        print("\nVERIFY_FAIL")
        for f_ in fails:
            print("  -", f_)
        return 1
    print("\nVERIFY_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
