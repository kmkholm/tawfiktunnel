"""
Tiny, dependency-free QR code generator - just enough to turn a short URL into a
code you can scan from a phone.

Why it lives here
-----------------
The obvious way to "make a QR" is to call an online service like
`api.qrserver.com/?data=<url>`. That would hand your private tunnel URL to a
third party on every run - the exact opposite of what this project is for. So we
generate the code locally, on your own machine, with no network call and no
dependency.

Scope, on purpose
-----------------
Only what a tunnel URL needs: byte mode, error-correction level M, a single data
block, QR versions 1-3 (up to 44 bytes). Tunnel hostnames are short, so that is
plenty. Anything longer just returns None and the caller shows the plain URL.

The algorithm is the standard ISO/IEC 18004 one; the narrow scope removes the
multi-block interleaving and version-info that make full encoders large.
"""

# --- GF(256) arithmetic, primitive polynomial 0x11d --------------------------
_EXP = [0] * 512
_LOG = [0] * 256


def _init_tables():
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_init_tables()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int):
    """Generator polynomial for `degree` error-correction codewords."""
    poly = [1]
    for i in range(degree):
        # multiply poly by (x - a^i)
        new = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            new[j] ^= _gf_mul(coef, 1)
            new[j + 1] ^= _gf_mul(coef, _EXP[i])
        poly = new
    return poly


def _rs_encode(data: list, ec_len: int):
    gen = _rs_generator(ec_len)
    res = [0] * ec_len
    for byte in data:
        factor = byte ^ res[0]
        res = res[1:] + [0]
        for i in range(ec_len):
            res[i] ^= _gf_mul(gen[i + 1], factor)
    return res


# --- Per-version parameters (error-correction level M, single block) ---------
# version: (size, data_codewords, ec_codewords, [alignment-centre or None])
_PARAMS = {
    1: (21, 16, 10, None),
    2: (25, 28, 16, 18),
    3: (29, 44, 26, 22),
}


def _bch_format_bits(mask: int) -> list:
    """15-bit format information for EC level M (0b00) and the given mask."""
    fmt = (0b00 << 3) | mask           # 5 data bits: EC level M = 00, mask 0-7
    rem = fmt << 10
    g = 0b10100110111
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= g << (i - 10)
    bits = ((fmt << 10) | rem) ^ 0b101010000010010
    return [(bits >> i) & 1 for i in range(14, -1, -1)]


def _encode_data(payload: bytes, version: int) -> list:
    size, data_cw, ec_cw, _ = _PARAMS[version]
    bits = []

    def push(value, length):
        for i in range(length - 1, -1, -1):
            bits.append((value >> i) & 1)

    push(0b0100, 4)                    # byte mode
    push(len(payload), 8)              # char count (8 bits for versions 1-9)
    for byte in payload:
        push(byte, 8)

    capacity = data_cw * 8
    # Terminator: up to four zero bits, but not past capacity.
    push(0, min(4, capacity - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = [int("".join(str(b) for b in bits[i:i + 8]), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    i = 0
    while len(codewords) < data_cw:
        codewords.append(pad[i % 2])
        i += 1

    ec = _rs_encode(codewords, ec_cw)
    return codewords + ec


def _new_matrix(size: int):
    return [[None] * size for _ in range(size)]


def _place_finder(m, r, c):
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            rr, cc = r + dr, c + dc
            if 0 <= rr < len(m) and 0 <= cc < len(m):
                on = (0 <= dr <= 6 and dc in (0, 6)) or \
                     (0 <= dc <= 6 and dr in (0, 6)) or \
                     (2 <= dr <= 4 and 2 <= dc <= 4)
                m[rr][cc] = 1 if on else 0


def _place_alignment(m, centre):
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            on = max(abs(dr), abs(dc)) != 1
            m[centre + dr][centre + dc] = 1 if on else 0


def _reserve_matrix(version: int):
    """Matrix with every function pattern placed; data cells left as None."""
    size, _, _, align = _PARAMS[version]
    m = _new_matrix(size)

    _place_finder(m, 0, 0)
    _place_finder(m, 0, size - 7)
    _place_finder(m, size - 7, 0)

    for i in range(size):              # timing patterns
        if m[6][i] is None:
            m[6][i] = 1 if i % 2 == 0 else 0
        if m[i][6] is None:
            m[i][6] = 1 if i % 2 == 0 else 0

    if align is not None:
        _place_alignment(m, align)

    m[size - 8][8] = 1                 # always-dark module

    # Reserve format-info cells (value filled later) so data skips them.
    for i in range(9):
        if m[8][i] is None:
            m[8][i] = 2
        if m[i][8] is None:
            m[i][8] = 2
    for i in range(8):
        if m[8][size - 1 - i] is None:
            m[8][size - 1 - i] = 2
        if m[size - 1 - i][8] is None:
            m[size - 1 - i][8] = 2
    return m


_MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
]


def _place_data(m, bitstream, mask_fn):
    size = len(m)
    idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:                   # skip the vertical timing column
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for c in (col, col - 1):
                if m[row][c] is None:
                    bit = bitstream[idx] if idx < len(bitstream) else 0
                    idx += 1
                    if mask_fn(row, c):
                        bit ^= 1
                    m[row][c] = bit
        upward = not upward
        col -= 2


def _apply_format(m, mask):
    size = len(m)
    bits = _bch_format_bits(mask)
    # Around the top-left finder.
    coords1 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
               (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    for bit, (r, c) in zip(bits, coords1):
        m[r][c] = bit
    # Split across the other two finders.
    coords2 = [(size - 1 - i, 8) for i in range(7)] + [(8, size - 8 + i) for i in range(8)]
    for bit, (r, c) in zip(bits, coords2):
        m[r][c] = bit


def _penalty(m):
    """Standard mask-penalty score; lower is more scannable."""
    size = len(m)
    score = 0
    # Rule 1: runs of five or more same-colour modules in a row/column.
    for line in (m, [[m[r][c] for r in range(size)] for c in range(size)]):
        for row in line:
            run = 1
            for i in range(1, size):
                if row[i] == row[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        score += 3 + (run - 5)
                    run = 1
            if run >= 5:
                score += 3 + (run - 5)
    # Rule 2: 2x2 blocks of one colour.
    for r in range(size - 1):
        for c in range(size - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like 1:1:3:1:1 patterns.
    pat1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pat2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(size):
        for c in range(size - 10):
            seg = [m[r][c + k] for k in range(11)]
            if seg == pat1 or seg == pat2:
                score += 40
    for c in range(size):
        for r in range(size - 10):
            seg = [m[r + k][c] for k in range(11)]
            if seg == pat1 or seg == pat2:
                score += 40
    # Rule 4: overall dark/light balance.
    dark = sum(cell for row in m for cell in row)
    ratio = dark * 100 // (size * size)
    score += (abs(ratio - 50) // 5) * 10
    return score


def matrix(data: str):
    """
    Return the QR modules as a list of rows of 0/1, or None if `data` is too long
    for the small versions this encoder supports.
    """
    payload = data.encode("utf-8")
    version = next((v for v in (1, 2, 3) if len(payload) <= _PARAMS[v][1]), None)
    if version is None:
        return None

    codewords = _encode_data(payload, version)
    bitstream = [(cw >> i) & 1 for cw in codewords for i in range(7, -1, -1)]

    best = None
    for mask in range(8):
        trial = [row[:] for row in _reserve_matrix(version)]
        _place_data(trial, bitstream, _MASKS[mask])
        _apply_format(trial, mask)
        clean = [[0 if cell == 2 else cell for cell in row] for row in trial]
        pen = _penalty(clean)
        if best is None or pen < best[0]:
            best = (pen, clean)
    return best[1]


def render(data: str, quiet: int = 2):
    """
    Return the QR as text lines using half-block characters (two modules stacked
    per character row, so the code stays roughly square in a terminal), or None
    if it cannot be encoded. Dark modules print as blocks on the terminal's own
    background, which most phone cameras read fine.
    """
    m = matrix(data)
    if m is None:
        return None
    size = len(m)
    grid = [[0] * (size + 2 * quiet) for _ in range(size + 2 * quiet)]
    for r in range(size):
        for c in range(size):
            grid[r + quiet][c + quiet] = m[r][c]

    lines = []
    for r in range(0, len(grid), 2):
        row = ""
        for c in range(len(grid[0])):
            top = grid[r][c]
            bottom = grid[r + 1][c] if r + 1 < len(grid) else 0
            if top and bottom:
                row += "█"        # full block
            elif top:
                row += "▀"        # upper half
            elif bottom:
                row += "▄"        # lower half
            else:
                row += " "
        lines.append(row)
    return lines
