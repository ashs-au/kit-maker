import os
import re
import struct

# =====================================================================
# 1. CUSTOMIZABLE PAD LAYOUT & KEYWORD RULES
# Pad indices: 0=A01, 1=A02, 2=A03, 3=A04 ... 15=A16
# Order of rules matters (e.g., check 'open' hats before general 'hat')
# =====================================================================
PAD_LAYOUT = [
    {
        "name": "Kicks",
        "pads": (0, 4, 8, 12),   # A01, A05, A09, A13 (Col 1)
        "keywords": ("kick", "kik", "bd", "bassdrum", "808", "sub")
    },
    {
        "name": "Snares & Claps",
        "pads": (1, 5, 9, 13),   # A02, A06, A10, A14 (Col 2)
        "keywords": ("snare", "snr", "sd", "clap", "clp", "rim", "snap")
    },
    {
        "name": "Open Hats",
        "pads": (10, 14),        # A11, A15 (Col 3 top)
        "keywords": ("open", "oh", "ophat", "openhat", "o_hat", "ohat")
    },
    {
        "name": "Closed Hats",
        "pads": (2, 6),          # A03, A07 (Col 3 bottom)
        "keywords": ("hat", "hh", "ch", "closed", "clhat", "c_hat", "chat", "hihat")
    },
    {
        "name": "Percussion & FX",
        "pads": (3, 7, 11, 15),  # A04, A08, A12, A16 (Col 4)
        "keywords": ("perc", "tom", "conga", "bongo", "shaker", "tamb", "cowbell", "crash", "ride", "cym", "fx", "vox")
    }
]


def assign_sounds_to_pads(wav_files):
    """Routes up to 16 wav filenames into the 16 Bank A pad slots."""
    assigned = [None] * 16
    unassigned = []

    for wav in sorted(wav_files)[:16]:
        # Clean filename for matching (lowercase, split on non-alphanumeric)
        clean_name = os.path.splitext(wav)[0].lower()
        tokens = set(re.split(r'[^a-z0-9]+', clean_name))
        placed = False

        for rule in PAD_LAYOUT:
            # Match either whole word tokens or substrings
            if any(kw in tokens or kw in clean_name for kw in rule["keywords"]):
                for pad_idx in rule["pads"]:
                    if assigned[pad_idx] is None:
                        assigned[pad_idx] = wav
                        placed = True
                        break
            if placed:
                break

        if not placed:
            unassigned.append(wav)

    # Spill any unmatched or overflow samples into remaining open pads (A01 -> A16)
    for wav in unassigned:
        for pad_idx in range(16):
            if assigned[pad_idx] is None:
                assigned[pad_idx] = wav
                break

    return assigned

def make_unique_16char_name(base_name, used_names):
    """Ensures sample names fit the 16-char MPC limit without collisions."""
    candidate = base_name[:16]
    counter = 1
    while candidate.lower() in used_names:
        suffix = f"_{counter}"
        candidate = f"{base_name[:16 - len(suffix)]}{suffix}"
        counter += 1
    used_names.add(candidate.lower())
    return candidate

def create_mpc1000_pgm(folder_path):
    folder_name = os.path.basename(os.path.normpath(folder_path))
    pgm_name = folder_name[:16]

    wavs = [f for f in os.listdir(folder_path) if f.lower().endswith('.wav') and not f.startswith('._')]
    if not wavs:
        return

    pad_map = assign_sounds_to_pads(wavs)
    used_names = set()

    # 1. Header (24 bytes): Size (0x2A04), padding, "MPC1000 PGM 1.00"
    buf = bytearray(0x2A04)
    struct.pack_into('<H', buf, 0x00, 0x2A04)
    buf[0x04:0x14] = b'MPC1000 PGM 1.00'

     # 2. Sample & Pad Data (64 pads * 164 bytes each, starting at 0x18)
    for pad_idx in range(64):
        pad_offset = 0x18 + (pad_idx * 164)

        if pad_idx < 16 and pad_map[pad_idx] is not None:
            orig_wav = pad_map[pad_idx]
            raw_base = os.path.splitext(orig_wav)[0]
            safe_base = make_unique_16char_name(raw_base, used_names)
            safe_wav = f"{safe_base}.wav"

            if orig_wav != safe_wav:
                os.rename(
                    os.path.join(folder_path, orig_wav),
                    os.path.join(folder_path, safe_wav)
                )

            # Sample name (16 bytes ASCII, null-padded)
            buf[pad_offset:pad_offset + len(safe_base)] = safe_base.encode('ascii', 'ignore')
            buf[pad_offset + 0x11] = 100 # Sample Layer Level = 100
            buf[pad_offset + 0x13] = 127 # Velocity Range High = 127

        # Pad Voice & Envelope defaults (after 4 sample layers = 96 bytes / 0x60)
        pad_ctrl = pad_offset + 0x60
        buf[pad_ctrl + 0x00] = 1   # Voice overlap: 1 = MONO (0 = Poly)
        buf[pad_ctrl + 0x01] = 0   # Play mode: 0 = ONE SHOT (1 = Note On)
        buf[pad_ctrl + 0x02] = 1 if pad_idx in MUTE_GROUP_1_PADS else 0  # Mute Group 1 for Hats
        buf[pad_ctrl + 0x0B] = 100 # Velocity to Level = 100

        # Pad Mixer / OUT-FX defaults
        buf[pad_offset + 0x8F] = 100 # Pad Mixer Level = 100
        buf[pad_offset + 0x90] = 50  # Pad Mixer Pan = MID (50)
        buf[pad_offset + 0x91] = 0   # Output = ST (0)

    # 3. Chromatic MIDI Note Mapping (JJOS standard: A01 = 36 ... D16 = 99)
    for i in range(64):
        buf[0x2918 + i] = 36 + i

    out_path = os.path.join(folder_path, f"{pgm_name}.pgm")
    with open(out_path, 'wb') as f:
        f.write(buf)
    print(f"Built kit: {pgm_name}.pgm")

if __name__ == "__main__":
    # Drag and drop your main folder into Terminal or paste the path below:
    root_dir = input("Drag your master kits folder here and press Enter: ").strip().strip("'\"")
    # Handle macOS Terminal backslash-escaped spaces
    root_dir = root_dir.replace("\\ ", " ")

    if os.path.isdir(root_dir):
        for entry in sorted(os.scandir(root_dir), key=lambda e: e.name):
            if entry.is_dir():
                create_mpc1000_pgm(entry.path)
        print("Done!")
    else:
        print(f"Folder not found: {root_dir}")
