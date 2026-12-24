// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Host port: SPI mode 0, MSB first, oversampled by the system clock.
//   header: {write, addr[14:0]}; reads then skip 16 clocks; then 32-bit words.
//   The address advances by one per word except on FIFO registers.
module vn_spi (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        sck,
    input  wire        cs_n,
    input  wire        mosi,
    output wire        miso,
    output reg  [14:0] addr,
    output reg         wr,          // one pulse, wdata valid
    output reg  [31:0] wdata,
    output reg         rd_req,      // one pulse: start fetching addr
    input  wire [31:0] rdata,       // valid a few clocks later
    output reg         rd_ack,      // one pulse: host has begun to read this word
    input  wire        hold_addr    // addr is a FIFO
);
  reg [2:0] s_sck, s_cs;
  reg [1:0] s_mosi;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin s_sck <= 3'd0; s_cs <= 3'd7; s_mosi <= 2'd0; end
    else begin
      s_sck <= {s_sck[1:0], sck}; s_cs <= {s_cs[1:0], cs_n}; s_mosi <= {s_mosi[0], mosi};
    end
  wire rise = s_sck[1] & ~s_sck[2];
  wire sel  = ~s_cs[1];

  reg [1:0]  ph;                    // 0 header, 1 write data, 2 dummy, 3 read data
  reg [4:0]  n;
  reg [31:0] sh, so;
  reg        ack_pend, step;
  assign miso = so[31];
  wire [31:0] shn = {sh[30:0], s_mosi[1]};
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ph <= 2'd0; n <= 5'd0; sh <= 32'd0; so <= 32'd0; addr <= 15'd0; wr <= 1'b0; wdata <= 32'd0;
      rd_req <= 1'b0; rd_ack <= 1'b0; ack_pend <= 1'b0; step <= 1'b0;
    end else begin
      wr <= 1'b0; rd_req <= 1'b0; rd_ack <= 1'b0; step <= 1'b0;
      if (wr | step) begin
        if (!hold_addr) addr <= addr + 15'd1;
        if (step) rd_req <= 1'b1;
      end
      if (!sel) begin ph <= 2'd0; n <= 5'd0; ack_pend <= 1'b0; end
      else if (rise) begin
        sh <= shn;
        // MISO moves 2-3 clocks after the rising edge at which the host sampled
        // it; that leaves almost a whole SCK period for the trip back
        if ((ph == 2'd2 && n == 5'd15) || (ph == 2'd3 && n == 5'd31)) so <= rdata;
        else so <= {so[30:0], 1'b0};
        n  <= n + 5'd1;
        case (ph)
          2'd0: if (n == 5'd15) begin
              n <= 5'd0; addr <= shn[14:0];
              if (shn[15]) ph <= 2'd1; else begin ph <= 2'd2; rd_req <= 1'b1; end
            end
          2'd1: if (n == 5'd31) begin wdata <= shn; wr <= 1'b1; end
          2'd2: if (n == 5'd15) begin ph <= 2'd3; n <= 5'd0; ack_pend <= 1'b1; end
          default: begin
            // the first clock of a word consumes it (a FIFO word is popped only now)
            if (ack_pend) begin rd_ack <= 1'b1; ack_pend <= 1'b0; end
            if (n == 5'd1) step <= 1'b1;
            if (n == 5'd31) ack_pend <= 1'b1;
          end
        endcase
      end
    end
`ifdef VN_PROPS
`include "spi_props.vh"
`endif
endmodule
