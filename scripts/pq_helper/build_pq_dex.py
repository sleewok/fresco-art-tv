"""Builds fresco_pq.jar: a ~1.5 KB program that runs on the TV and sets its picture
backlight, with no key presses and no screen change.

Why it exists: the picture backlight (Settings > Picture > Backlight, 0-100) is not in
the Android settings database. The Settings app sets it with two binder calls:
    IAidlRtkTvService.createPQ(client)   -> IAidlRtkPQ
    IAidlRtkPQ.setBacklight(n)
The ADB shell is not allowed to pass a callback binder to the TV service (SELinux:
`denied { transfer } ... hal_tv_aidl_default`), but it may pass none, so the client is
null. Tested on the onn Fresco R10G (Android 14) on 2026-12-02: the panel follows
(`PQControl applyBacklightSetting input=N`), and the vendor services stay up.

There is no Java toolchain here, so the dex file is assembled by hand (class
fresco.Pq, one static method). A broken build fails to load; it cannot change the TV.

Run on the TV (about 2.5 s, mostly JVM start-up):
    CLASSPATH=/data/local/tmp/fresco_pq.jar:/system/framework/vendor.rtk.tv-V1-java.jar \
        app_process /system/bin fresco.Pq <0-100 | -1>
Prints the backlight after the call. -1 only reads it.

Usage: python build_pq_dex.py <out_dir>   (writes fresco_pq.jar into <out_dir>)
"""
import hashlib
import os
import struct
import sys
import zipfile
import zlib

SM = 'Landroid/os/ServiceManager;'
IB = 'Landroid/os/IBinder;'
SVC = 'Lvendor/rtk/tv/IAidlRtkTvService;'
SVCS = 'Lvendor/rtk/tv/IAidlRtkTvService$Stub;'
PQ = 'Lvendor/rtk/tv/IAidlRtkPQ;'
CL = 'Lvendor/rtk/tv/IAidlRtkPQClient;'
OBJ = 'Ljava/lang/Object;'
STR = 'Ljava/lang/String;'
INT = 'Ljava/lang/Integer;'
SYS = 'Ljava/lang/System;'
PS = 'Ljava/io/PrintStream;'
MAIN = 'Lfresco/Pq;'
SVC_NAME = 'vendor.rtk.tv.IAidlRtkTvService/default'

# name -> (class, method, return type, [param types])
M = {
    'getService': (SM, 'getService', IB, [STR]),
    'asInterface': (SVCS, 'asInterface', SVC, [IB]),
    'createPQ': (SVC, 'createPQ', PQ, [CL]),
    'setBL': (PQ, 'setBacklight', 'I', ['I']),
    'getBL': (PQ, 'getBacklight', 'I', []),
    'parseInt': (INT, 'parseInt', 'I', [STR]),
    'println': (PS, 'println', 'V', ['I']),
    'main': (MAIN, 'main', 'V', ['[' + STR]),
}
F = {'out': (SYS, 'out', PS)}

strings, types = set(), set()


def T(t):
    types.add(t)
    strings.add(t)


def shorty(r, ps):
    f = lambda t: 'L' if t[0] in 'L[' else t
    return f(r) + ''.join(f(p) for p in ps)


for c, n, r, ps in M.values():
    T(c); T(r); [T(p) for p in ps]
    strings.update((n, shorty(r, ps)))
for c, n, t in F.values():
    T(c); T(t); strings.add(n)
T(OBJ)
strings.add(SVC_NAME)

S = sorted(strings)
sidx = {s: i for i, s in enumerate(S)}
TL = sorted(types, key=lambda t: sidx[t])
tidx = {t: i for i, t in enumerate(TL)}
protos = {(r, tuple(ps)) for c, n, r, ps in M.values()}
PL = sorted(protos, key=lambda p: (tidx[p[0]], [tidx[x] for x in p[1]]))
pidx = {p: i for i, p in enumerate(PL)}
FL = sorted(F.values(), key=lambda f: (tidx[f[0]], sidx[f[1]], tidx[f[2]]))
fidx = {f[1]: i for i, f in enumerate(FL)}
ML = sorted(M.items(), key=lambda kv: (tidx[kv[1][0]], sidx[kv[1][1]],
                                      pidx[(kv[1][2], tuple(kv[1][3]))]))
midx = {k: i for i, (k, v) in enumerate(ML)}


def w(*x):
    return list(x)


def inv(op, key, regs):
    cnt = len(regs)
    c, d, e, f, g = list(regs) + [0] * (5 - cnt)
    return w(op | cnt << 12 | g << 8, midx[key], c | d << 4 | e << 8 | f << 12)


def uleb(v):
    o = bytearray()
    while True:
        b = v & 0x7f
        v >>= 7
        if v:
            o.append(b | 0x80)
        else:
            o.append(b)
            return bytes(o)


def main_code():
    # v0 service/pq-less temp, v1 pq, v2 level, v3 System.out, v4 = args (p0)
    c = []
    c += w(0x1a | 0 << 8, sidx[SVC_NAME])                  # const-string v0
    c += inv(0x71, 'getService', [0]) + w(0x0c | 0 << 8)   # invoke-static, move-result-object v0
    c += inv(0x71, 'asInterface', [0]) + w(0x0c | 0 << 8)  # v0 = IAidlRtkTvService
    c += w(0x12 | 1 << 8 | 0 << 12)                        # const/4 v1, 0  (null client)
    c += inv(0x72, 'createPQ', [0, 1]) + w(0x0c | 1 << 8)  # v1 = IAidlRtkPQ
    c += w(0x12 | 2 << 8 | 0 << 12)                        # const/4 v2, 0
    c += w(0x46 | 2 << 8, 4 | 2 << 8)                      # aget-object v2, v4, v2  (args[0])
    c += inv(0x71, 'parseInt', [2]) + w(0x0a | 2 << 8)     # v2 = parseInt(args[0])
    set_call = inv(0x72, 'setBL', [1, 2]) + w(0x0a | 2 << 8)
    c += w(0x3a | 2 << 8, 2 + len(set_call))               # if-ltz v2, skip the set (read-only)
    c += set_call
    c += inv(0x72, 'getBL', [1]) + w(0x0a | 2 << 8)        # v2 = getBacklight()
    c += w(0x62 | 3 << 8, fidx['out'])                     # sget-object v3, System.out
    c += inv(0x6e, 'println', [3, 2])                      # println(v2)
    c += w(0x000e)                                         # return-void
    return c


def build():
    insns = main_code()
    code = struct.pack('<HHHHII', 5, 1, 2, 0, 0, len(insns)) + \
        b''.join(struct.pack('<H', x & 0xffff) for x in insns)
    n_s, n_t, n_p, n_f, n_m, n_c = len(S), len(TL), len(PL), len(FL), len(ML), 1
    off_s = 0x70
    off_t = off_s + 4 * n_s
    off_p = off_t + 4 * n_t
    off_f = off_p + 12 * n_p
    off_m = off_f + 8 * n_f
    off_c = off_m + 8 * n_m
    off_data = off_c + 32 * n_c
    data = bytearray()

    def at():
        return off_data + len(data)

    def align(a):
        while at() % a:
            data.append(0)

    str_off = []
    for s in S:
        str_off.append(at())
        data += uleb(len(s)) + s.encode('utf8') + b'\0'
    tl_off = {}
    for p in PL:
        if p[1]:
            align(4)
            tl_off[p] = at()
            data += struct.pack('<I', len(p[1])) + b''.join(struct.pack('<H', tidx[x]) for x in p[1])
            if len(p[1]) % 2:
                data += b'\0\0'
    align(4)
    code_off = at()
    data += code
    cd = at()
    data += uleb(0) + uleb(0) + uleb(1) + uleb(0) + uleb(midx['main']) + uleb(0x9) + uleb(code_off)
    align(4)
    map_off = at()
    items = [(0x0000, 1, 0), (0x0001, n_s, off_s), (0x0002, n_t, off_t), (0x0003, n_p, off_p),
             (0x0004, n_f, off_f), (0x0005, n_m, off_m), (0x0006, n_c, off_c),
             (0x2002, n_s, str_off[0]),
             (0x1001, len(tl_off), min(tl_off.values())),
             (0x2001, 1, code_off), (0x2000, 1, cd), (0x1000, 1, map_off)]
    data += struct.pack('<I', len(items)) + b''.join(struct.pack('<HHII', t, 0, c, o) for t, c, o in items)
    total = off_data + len(data)
    hdr = bytearray(0x70)
    hdr[0:8] = b'dex\n035\0'
    struct.pack_into('<III', hdr, 32, total, 0x70, 0x12345678)
    struct.pack_into('<I', hdr, 52, map_off)
    for off, (n, o) in ((56, (n_s, off_s)), (64, (n_t, off_t)), (72, (n_p, off_p)),
                        (80, (n_f, off_f)), (88, (n_m, off_m)), (96, (n_c, off_c)),
                        (104, (len(data), off_data))):
        struct.pack_into('<II', hdr, off, n, o)
    body = bytearray()
    for o in str_off:
        body += struct.pack('<I', o)
    for t in TL:
        body += struct.pack('<I', sidx[t])
    for r, ps in PL:
        body += struct.pack('<III', sidx[shorty(r, ps)], tidx[r], tl_off.get((r, ps), 0))
    for c, n, t in FL:
        body += struct.pack('<HHI', tidx[c], tidx[t], sidx[n])
    for k, (c, n, r, ps) in ML:
        body += struct.pack('<HHI', tidx[c], pidx[(r, tuple(ps))], sidx[n])
    body += struct.pack('<IIIIIIII', tidx[MAIN], 1, tidx[OBJ], 0, 0xffffffff, 0, cd, 0)
    out = bytearray(hdr) + body + data
    assert len(out) == total
    out[12:32] = hashlib.sha1(bytes(out[32:])).digest()
    struct.pack_into('<I', out, 8, zlib.adler32(bytes(out[12:])) & 0xffffffff)
    return bytes(out)


if __name__ == '__main__':
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'fresco_pq.jar')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo('classes.dex', (2026, 1, 1, 0, 0, 0)), build())
    print(path)
