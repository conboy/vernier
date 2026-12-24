`timescale 1ns/1ps
// Behavioural stand-ins for the Xilinx primitives in top.v.
module IBUF (input I, output O); assign O = I; endmodule
module BUFG (input I, output O); assign O = I; endmodule
module PLLE2_ADV #(parameter CLKIN1_PERIOD=0, CLKFBOUT_MULT=0, DIVCLK_DIVIDE=0, CLKOUT0_DIVIDE=0)
 (input CLKIN1,CLKIN2,CLKINSEL,CLKFBIN,RST,PWRDWN,DEN,DWE,DCLK, input [6:0] DADDR, input [15:0] DI,
  output CLKFBOUT, output reg CLKOUT0, output reg LOCKED);
  initial begin CLKOUT0=0; LOCKED=0; #500 LOCKED=1; end
  always #8.333 CLKOUT0 = ~CLKOUT0;
  assign CLKFBOUT = 0;
endmodule
module BSCANE2 #(parameter JTAG_CHAIN=1) (output reg TCK, TDI, SEL, CAPTURE, SHIFT, output UPDATE, DRCK, RESET, RUNTEST, TMS, input TDO);
  initial begin TCK=0; TDI=0; SEL=0; CAPTURE=0; SHIFT=0; end
endmodule
module IOBUF (input I, input T, output O, inout IO);
  assign IO = T ? 1'bz : I;
  assign O = IO !== 1'b0;                     // pulled up
endmodule
module FDRE #(parameter INIT=1'b0) (input C, CE, R, D, output reg Q);
  initial Q = INIT;
  always @(posedge C) if (R) Q <= 1'b0; else if (CE) Q <= D;
endmodule
