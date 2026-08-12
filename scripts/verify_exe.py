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
    for name, t in binaries.items():
        data = archive.extract(name)
        bundled_md5[os.path.basename(name).lower()] = md5_file(data)

    if BAD_PATH_DLL in bundled_md5:
        fails.append(f"不应打包 {BAD_PATH_DLL}（python37 不需要；存在即坏的垫片）")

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
