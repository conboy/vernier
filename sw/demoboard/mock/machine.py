# The two classes of MicroPython's machine module that vernier_board.py uses.  A transfer goes out on
# stdout and its answer comes back on stdin (try_it.py is at the other end, with the simulated chip).
import sys


class Pin:
    OUT = 1

    def __init__(self, name):
        self.name, self.level = name, None

    def init(self, mode, value=None):
        self.mode, self.level = mode, value

    def value(self, v):
        self.level = v


class SoftSPI:
    def __init__(self, baudrate, polarity, phase, sck, mosi, miso):
        assert (polarity, phase, sck.name, mosi.name, miso.name) == (0, 0, "ui_in5", "ui_in7", "uo_out7")

    def write_readinto(self, data, answer):
        assert CS.level == 0
        print("SPI", "".join("%02x" % b for b in data))
        s = sys.stdin.readline().strip()
        for i in range(len(answer)):
            answer[i] = int(s[2 * i:2 * i + 2], 16)


CS = Pin("ui_in6")
