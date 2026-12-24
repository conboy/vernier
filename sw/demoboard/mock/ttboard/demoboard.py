# What vernier_board.py uses of Tiny Tapeout's SDK, and the order in which it must use it.
import machine


class Project:
    def enable(self):
        BOARD.did("enable")


class Shuttle:
    tt_um_conboy_vernier = Project()


class Pins:
    pin_ui_in5, pin_ui_in6, pin_ui_in7, pin_uo_out7 = machine.Pin("ui_in5"), machine.CS, machine.Pin("ui_in7"), machine.Pin("uo_out7")


class DemoBoard:
    shuttle, pins, mode, log = Shuttle(), Pins(), None, []

    @staticmethod
    def get():
        return BOARD

    def did(self, what):
        self.log.append(what)

    def reset_project(self, put_in_reset):
        self.did("reset" if put_in_reset else "go")
        if not put_in_reset:
            assert self.log == ["enable", "reset", "clock", "go"] and self.mode == 1 and machine.CS.level == 1, self.log

    def clock_project_PWM(self, hz):
        assert hz == 60000000
        self.did("clock")


BOARD = DemoBoard()
