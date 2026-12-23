// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Host link over the JTAG cable: one scan of USER1 is one SPI transaction.
//   TDI: any number of 0s, a 1, a 16-bit header (MSB first), then the payload
//     header 0nnn..: n bits of payload go to the chip's SPI port; its MISO
//                    comes back on TDO, bit for bit
//     header 1ccc..: c is the new control register; TDO then carries 64 status
//                    bits.  Header FFFF reads the status and leaves control alone.
// The count matters: bypassed devices in the scan chain (the Zynq's ARM DAP)
// add clocks, and a stray SPI clock after a read would pop a queue.
module jtag_spi (
    input  wire        tck, input wire tdi, input wire sel, input wire capture, input wire shift,
    output wire        tdo,
    output wire        sck, output reg cs_n, output wire mosi, input wire miso,
    output reg  [14:0] ctl,
    output reg         snap,        // toggles at the start of a scan: take a status snapshot
    input  wire [63:0] stat         // stable from a few chip clocks after that
);
  reg [1:0]  st;                    // 0 wait for the 1, 1 header, 2 SPI, 3 status
  reg [4:0]  n;
  reg [14:0] left;
  reg [15:0] h;
  reg [63:0] so;
  reg        en;
  wire [15:0] hn = {h[14:0], tdi};
  initial begin st = 0; n = 0; left = 0; h = 0; so = 0; en = 0; cs_n = 1; ctl = 0; snap = 0; end
  always @(posedge tck)
    if (!(sel & shift)) begin
      cs_n <= 1'b1; st <= 2'd0; left <= 15'd0; n <= 5'd0;
      if (sel & capture) snap <= ~snap;
    end else begin
      so <= {so[62:0], 1'b0};
      case (st)
        2'd0: if (tdi) st <= 2'd1;
        2'd1: begin
          h <= hn; n <= n + 5'd1;
          if (n == 5'd15) begin
            if (hn[15]) begin
              st <= 2'd3; so <= stat;
              if (hn != 16'hffff) ctl <= hn[14:0];
            end else begin st <= 2'd2; left <= hn[14:0]; cs_n <= 1'b0; end
          end
        end
        2'd2: if (left != 15'd0) left <= left - 15'd1;
        default: ;
      endcase
    end
  // the enable moves while TCK is low, so the gated clock has no glitches
  always @(negedge tck) en <= (left != 15'd0) & ~cs_n;
  assign sck  = tck & en;
  assign mosi = tdi;
  assign tdo  = (st == 2'd3) ? so[63] : miso;
endmodule
