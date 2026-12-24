// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Logic analyser for the pads: one word {clocks since the word before, state}
// for every change, 16384 words.  It sees the chip from outside, and what it saw
// goes to protocol decoders that other people wrote (sigrok).
//   SPI, the same framing as the chip's host port:
//   0x0000 + n: word n;  0x4000: words recorded so far; writing s starts over and
//   looks at the pads every 2^s clocks only (time then counts in these steps), for slow protocols
module logic_an (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] in,          // asynchronous
    input  wire        sck, input wire cs_n, input wire mosi,
    output wire        miso
);
  wire        wr, rd;
  wire [14:0] addr;
  wire [31:0] wdata;
  reg  [31:0] rdata;
  vn_spi u_spi (.clk(clk), .rst_n(rst_n), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(miso), .addr(addr),
                .wr(wr), .wdata(wdata), .rd_req(rd), .rdata(rdata), .rd_ack(), .hold_addr(1'b0));

  (* ram_style = "block" *) reg [31:0] mem [0:16383];
  reg  [15:0] a, b, last, dt;
  reg  [14:0] n;
  reg         we, first;
  reg  [13:0] wa;
  reg  [31:0] wd, q;
  wire        full = n[14];
  reg  [3:0]  slow;
  reg  [14:0] pre;                          // a tick when its low `slow` bits are all ones
  wire        tick = &(pre | ~((15'd1 << slow) - 15'd1));
  always @(posedge clk) begin
    a <= in; b <= a;
    if (we) mem[wa] <= wd;
    q <= mem[addr[13:0]];
    if (rd) rdata <= 32'd0;                 // (settles long before the port needs it)
    else    rdata <= addr[14] ? {17'd0, n} : q;
  end
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin n <= 15'd0; dt <= 16'd0; last <= 16'd0; we <= 1'b0; first <= 1'b1; wa <= 14'd0; wd <= 32'd0; slow <= 4'd0; pre <= 15'd0; end
    else begin
      we <= 1'b0; pre <= pre + 15'd1;
      if (wr & addr[14]) begin n <= 15'd0; first <= 1'b1; slow <= wdata[3:0]; pre <= 15'd0; end
      else if (!full & tick) begin
        dt <= dt + 16'd1;
        if (first | b != last | (&dt)) begin
          we <= 1'b1; wa <= n[13:0]; wd <= {first ? 16'd0 : dt, b};
          n <= n + 15'd1; last <= b; dt <= 16'd1; first <= 1'b0;
        end
      end
    end
endmodule
