"""Read HW410 bench zero calibration over direct USB without starting HFI."""
import argparse
import json
import struct
import time

from hfi_trace import usb, require

FIELDS = ("flags samples count peak idle_fail bus_fail range_fail noise_fail "
          "last_a last_b last_mv sum_a sum_b raw_a raw_b mv ccer ccmr1 ccmr2").split()


def read(link, cmd, payload=b""):
    link.send(bytes([cmd]) + payload)
    return link.read(cmd, time.monotonic() + 2)


def decode(packet, config):
    require(len(packet) == 104 and packet[:4] in (b"ZC02", b"ZC03"), "Unknown calibration response")
    require(len(config) == 488 and config[:4] == bytes.fromhex("57ad8f53"), "Unknown MC layout")
    row = dict(zip(FIELDS, struct.unpack_from(">19I", packet, 4)))
    stats = struct.unpack_from(">6I", packet, 80)
    row["max_variance"] = [v / 4096 for v in stats[:2]]
    row["mean_span"] = [v / 64 for v in stats[2:4]]
    row["max_deviation"] = [v / 64 for v in stats[4:]]
    row["offsets"] = struct.unpack_from(">2f", config, 280)
    row["done"] = bool(row["flags"] & 2)
    row["idle_snapshot"] = (row["flags"] & 61 == 25 and row["ccer"] & 0xfff == 0x111
                            and row["ccmr1"] & 0x7373 == 0x4040 and row["ccmr2"] & 0x73 == 0x40)
    delayed = packet[:4] == b"ZC03"
    row["failed"] = bool(row["flags"] & 64)
    def expected(total):
        if not delayed:
            return total / 512
        return struct.unpack(">f", struct.pack(">f", total / 12500))[0]
    row["verified"] = (row["idle_snapshot"] and row["done"] and not row["failed"]
                       and row["count"] == (12500 if delayed else 4608)
                       and all(0 < v <= 36 for v in row["max_variance"])
                       and max(row["mean_span"]) <= 3 and max(row["max_deviation"]) <= 24
                       and 10500 <= row["last_mv"] <= 12600
                       and all(abs(v-2048) <= 64 for v in row["offsets"])
                       and row["offsets"] == (expected(row["sum_a"]), expected(row["sum_b"])))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usb", default="auto")
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    with usb(args.usb) as link:
        link.identify(args.commit)
        require(read(link, 0)[26:].startswith(b"HFI_BENCH\0"), "Expected HFI_BENCH")
        for _ in range(12):
            row = decode(read(link, 36, b"ZC03"), read(link, 14))
            print(json.dumps(row), flush=True)
            if row["failed"]:
                raise SystemExit("Calibration rejected for this boot. HFI inhibited.")
            if row["verified"]:
                return
            time.sleep(0.4)
    raise SystemExit("Passive offsets not verified during observation")


if __name__ == "__main__":
    main()
