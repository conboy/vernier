// SPDX-License-Identifier: Apache-2.0
// Host port, for any transaction of any length and any host that holds each level of SCK for at
// least two clocks and leaves SCK low while it moves CS.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  // the pins, one to three clocks ago
  reg [2:0] p_sck, p_cs;  reg [1:0] p_mosi;
  always @(posedge clk) if (!rst_n) begin p_sck <= 3'd0; p_cs <= 3'd7; p_mosi <= 2'd0; end
                        else begin p_sck <= {p_sck[1:0], sck}; p_cs <= {p_cs[1:0], cs_n}; p_mosi <= {p_mosi[0], mosi}; end
  always @* if (rst_n) assume ((sck == p_sck[0] || p_sck[0] == p_sck[1]) && (cs_n == p_cs[0] || (!sck && !p_sck[0])));
  wire        take = p_sck[1] & ~p_sck[2] & ~p_cs[1];        // the port sees a rising edge of SCK two clocks late

  // --- where the transaction is, counted from its start: 16 header bits, 16 idle ones in a read, words of 32
  reg  [4:0]  head, idle, k;  reg write;
  reg  [31:0] bits, out;                                     // the last 32 bits in; the word on its way out
  reg  [14:0] at;                                            // address of the current word
  wire        in_head = head != 5'd16, in_idle = ~in_head & ~write & (idle != 5'd16), in_word = ~in_head & ~in_idle;
  wire        last    = take & in_word & (k == 5'd31);
  always @(posedge clk) if (!rst_n) bits <= 32'd0; else if (take) bits <= {bits[30:0], p_mosi[1]};
  always @(posedge clk)
    if (!rst_n || p_cs[1]) begin head <= 5'd0; idle <= 5'd0; k <= 5'd0; write <= 1'b0; end
    else if (take) begin
      if (in_head) begin
        head <= head + 5'd1;
        if (head == 5'd15) write <= bits[14];
      end else if (in_idle) idle <= idle + 5'd1;
      else k <= k + 5'd1;
      if ((in_idle && idle == 5'd15) || (last && ~write)) out <= rdata;
    end
  // the address moves on after each word, unless the host is talking to a queue
  wire [14:0] onward = hold_addr ? addr : addr + 15'd1;
  reg  [14:0] nxt;  reg moved;                               // of the word after this one, and whether `addr` is already there
  always @(posedge clk) if (rst_n) begin
    if (step) begin nxt <= onward; moved <= 1'b1; end
    if (wr) at <= onward;
    if (last & ~write) begin at <= nxt; moved <= 1'b0; end
    if (take & in_head) begin moved <= 1'b0; if (head == 5'd15) at <= {bits[13:0], p_mosi[1]}; end
  end

  always @* if (rst_n) begin
    a_where: assert (head <= 5'd16 && idle <= 5'd16 && (~in_head || idle == 5'd0 && k == 5'd0) && (~write || idle == 5'd0) && (~in_idle || k == 5'd0));
    a_phase: assert (ph == (in_head ? 2'd0 : write ? 2'd1 : in_idle ? 2'd2 : 2'd3) && {1'b0, n} == (in_head ? head : in_idle ? idle : k));
    a_pins:  assert (s_sck == p_sck && s_cs == p_cs && s_mosi == p_mosi && ack_pend == (in_word && ~write && k == 5'd0));
    // the word goes out with its highest bit first; each bit is there when the host samples it
    if (in_word && ~write) a_shift: assert (so == out << k);
    if (sck && ~p_sck[0] && ~cs_n && in_word && ~write) a_miso: assert (miso == out[5'd31 - k]);
  end
  always @(posedge clk) if (rst_n && $past(rst_n)) begin
    a_sh:  assert (sh == bits);
    // a write: one pulse per complete word, with the word and its address.  A cut-off word does nothing
    a_wr:  assert (wr == ($past(last) && $past(write)));
    if (wr) a_word: assert (wdata == bits && addr == at);
    // a read: the first word is asked for with the last header bit, each later one early in the word before it
    a_step: assert (step == ($past(take && in_word && k == 5'd1) && !$past(write)));
    a_req: assert (rd_req == ($past(take && in_head && head == 5'd15) && !write || $past(step)));
    if (rd_req) a_raddr: assert (addr == ($past(step) ? nxt : at));
    // and the word that then goes out is the answer for that address
    if (~in_head) a_addr: assert (addr == (moved ? nxt : at) && moved == (in_word && ~write && k >= 5'd2 && !step));
    // a queue gives up a word when the host starts to read it, not when it was fetched
    a_ack: assert (rd_ack == ($past(take && in_word && k == 5'd0) && !$past(write)));
  end
  always @(posedge clk) if (rst_n) begin
    c_write: cover (wr && at[0]);
    c_read:  cover (rd_ack && at[0]);
    c_fifo:  cover (rd_ack && !moved && out[31] && hold_addr);
  end
