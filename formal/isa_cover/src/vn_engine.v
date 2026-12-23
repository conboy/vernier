// SPDX-License-Identifier: Apache-2.0
// Vernier engine: two cycles per instruction, every timed instruction lands
// on a deadline held in 1/64ths of a clock.  See docs/isa.md.
`default_nettype none
module vn_engine (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [17:0] now,
    input  wire        epoch,        // one pulse every 2^15 cycles, ages out old edges
    // host
    input  wire        run,
    input  wire [7:0]  entry,
    input  wire        clr_sticky,
    output wire [31:0] status,
    output wire [23:0] dbg_t,
    // program / data memory
    output reg         mem_en,
    output reg         mem_we,
    output reg  [9:0]  mem_addr,
    output reg  [3:0]  mem_bm,
    output reg  [31:0] mem_din,
    input  wire [31:0] mem_dout,
    // FIFOs
    input  wire [31:0] tx_data,
    input  wire        tx_empty,
    output wire        tx_pop,
    input  wire        tx_full,
    output reg         tx_feed,      // push mem_dout into the TX queue
    output reg  [31:0] rx_data,
    output reg         rx_push,
    output reg         rx_peer,      // the word is for the other engine's TX queue
    input  wire        rx_full,
    input  wire        px_full,      // the other engine's TX queue has no room
    // pins
    output reg  [3:0]  o_lvl,        // o_lvl[0]/o_frac go to the output line
    output reg  [5:0]  o_frac,
    output reg  [3:0]  o_oe,
    output reg  [2:0]  b_lvl,        // bus pins b1-b3: lanes 1-3 of a four bit wide `out`
    output reg         b_oe,
    output wire        fine_out,
    input  wire [3:0]  i_now,        // synchronised level (newest usable)
    input  wire [3:0]  i_prev,       // the same one cycle earlier
    input  wire        fine_bit,     // the level at the instant given one cycle earlier in
    output wire [5:0]  fine_frac,    // these two
    output wire        fine_zero,
    input  wire        fine_ev,
    input  wire        fine_pol,
    input  wire [23:0] fine_t,
    // shared flags
    input  wire [3:0]  flags,
    output reg  [3:0]  flag_set,
    output reg  [3:0]  flag_clr
);
  localparam S_HALT = 2'd0, S_FETCH = 2'd1, S_EXEC = 2'd2, S_MEM = 2'd3;

  reg [1:0]  state;
  reg [7:0]  pc, link;
  reg [31:0] ir, osr, isr, crc, poly;
  reg [15:0] c;
  reg [23:0] x, y, t;
  reg [21:0] p [0:3];
  reg [23:0] ctl;
  reg [5:0]  ocnt, icnt;
  reg        st_late, st_stuff, st_mm, st_ovf, st_halted;
  reg        lastb;
  reg [1:0]  ldsel;

  // ---- control register ------------------------------------------------------
  wire [1:0] c_w     = ctl[1:0];            // 0: 8, 1: 16, 2/3: 32 bits
  wire       c_msb   = ctl[2];
  wire       c_nrzi  = ctl[3];
  wire       c_inv   = ctl[4];
  wire       c_stuff = ctl[5];
  wire       c_same  = ctl[6];              // stuff after equal bits (CAN) / after ones (USB, HDLC)
  wire       c_src   = ctl[7];              // CRC and stuffing follow 0: out, 1: in
  wire       c_crc   = ctl[8];
  wire       c_apull = ctl[9];
  wire       c_apush = ctl[10];
  wire       c_track = ctl[11];
  wire       c_strict= ctl[12];
  wire       c_cinv  = ctl[13];
  assign     fine_out= ctl[14];
  wire       c_fine  = ctl[15];             // pin i0 is read through the input line
  wire       c_diff  = ctl[16];             // o1 is the complement of o0 for `out`
  wire [1:0] c_gain  = ctl[18:17];
  wire       c_usb   = ctl[20];             // `in` ignores samples taken while i0 and i1 are both low
  wire       c_feed  = ctl[21];             // copy Y words from address X to the TX queue
  wire       c_lim5  = ctl[19];             // 5 instead of 6 bits before a stuff bit
  wire       c_x4    = ctl[22];             // `out` and `in` move four bits, on o0+b1-b3 and i0-i3
  wire       c_peer  = ctl[23];             // autopush goes to the other engine's TX queue

  wire [5:0] width = (c_w == 2'd0) ? 6'd8 : (c_w == 2'd1) ? 6'd16 : 6'd32;

  wire       exec    = (state == S_EXEC) & run;

  // ---- decode ----------------------------------------------------------------
  wire       is_at   = ~ir[31];
  wire       at_dir  = ir[30];
  wire       is_br   = ir[31:30] == 2'b10;
  wire       is_dat  = ir[31:30] == 2'b11;
  wire [2:0] br      = ir[29:27];
  wire [3:0] op      = ir[29:26];
  localparam B_JMP = 3'd0, B_WAIT = 3'd1, B_WAITE = 3'd2, B_JEQ = 3'd3,
             B_CALL = 3'd4, B_RET = 3'd5, B_FLAG = 3'd6, B_SYS = 3'd7;
  localparam D_PULL = 4'd0, D_PUSH = 4'd1, D_LDI = 4'd2, D_ALU = 4'd3, D_LD = 4'd4, D_ST = 4'd5, D_CTL = 4'd6;

  wire [3:0] at_mask = ir[21:18];
  wire [3:0] at_val  = ir[17:14];
  wire       at_out  = ir[13];
  wire       at_in   = ir[12];
  wire [1:0] at_ipin = ir[11:10];
  wire       at_loop = ir[9];
  wire       at_outn = ir[8];

  // ---- deadline --------------------------------------------------------------
  // The increment depends only on the instruction and the period registers,
  // and nothing writes those between fetch and execute: it is worked out
  // while the instruction is fetched, off the critical path to T.
  wire [7:0]  dfield = is_at ? ir[29:22] : ir[18:11];
  wire [7:0]  dfield_f = ~mem_dout[31] ? mem_dout[29:22] : mem_dout[18:11];
  wire [21:0] psel_f   = p[dfield_f[5:4]];
  wire [21:0] pshr_f   = psel_f >> dfield_f[3:1];
  reg  [23:0] delta_f, delta;
  always @*
    case (dfield_f[7:6])
      2'b00: delta_f = {12'd0, dfield_f[5:0], 6'd0};
      2'b01: delta_f = {15'd0, dfield_f[5:0], 3'd0};
      2'b10: delta_f = {2'd0, pshr_f};
      default: delta_f = {2'd0, psel_f} + {{14{dfield_f[3]}}, dfield_f[3:0], 6'd0};
    endcase
  always @(posedge clk or negedge rst_n)
    if (!rst_n) delta <= 24'd0;
    else if (state == S_FETCH) delta <= delta_f;
  wire        at_now = is_at & (dfield[7:6] == 2'b10) & dfield[0];   // `at now`
  wire [23:0] t_pl_d;
  vn_add #(24) u_tn (.a(t), .b(delta), .ci(1'b0), .s(t_pl_d));
  wire [23:0] tn   = at_now ? {now, 6'd0} : t_pl_d;
  // now - tn[23:6] straight from t and delta: one carry-save step and one
  // carry chain, instead of the sum's carry chain followed by the difference's
  wire [6:0]  lo6  = {1'b0, t[5:0]} + {1'b0, delta[5:0]};
  wire        c6   = lo6[6];
  wire [17:0] ni   = ~t[23:6], nd = ~delta[23:6];
  wire [17:0] cs_s = now ^ ni ^ nd;
  wire [17:0] cs_c = (now & ni) | (now & nd) | (ni & nd);
  wire [17:0] cs_r;                                            // now + ~t + ~d + 2 - c6
  vn_add #(18) u_dn (.a(cs_s), .b({cs_c[16:0], ~c6}), .ci(1'b1), .s(cs_r));
  wire [17:0] dn   = at_now ? 18'd0 : cs_r;   // 0: on time, positive: late
  wire        due_now = ~dn[17];
  wire        late    = due_now && (dn != 18'd0);
  wire [5:0]  frac    = late ? 6'd0 : tn[5:0];   // too late: the nearest instant still within reach

  // ---- pins and events -------------------------------------------------------
  reg  [3:0] ev_v, ev_p, ev_old;
  reg [23:0] ev_t [0:3];
  wire [3:0] ce = i_now ^ i_prev;           // coarse edge, seen this cycle
  wire [17:0] now_m1 = now - 18'd1;         // the edge lies within half a cycle of this + 1/2
  integer k, n;

  // Does event descriptor d = {pin[2:0], type[2:0]} hold right now?
  //   types 0 low, 1 high, 2 rise, 3 fall, 4 any edge; pins 4-7 are flags
  // stored edge is newer than T (modulo 2^24): ev_t - t is positive.  The sign
  // comes from a prefix adder and the zero test compares directly, in parallel:
  // this decides whether a wait ends, and with it the next memory address.
  wire [3:0]  fresh;
  wire [23:0] age0, age1;
  vn_add #(24) u_age0 (.a(ev_t[0]), .b(~t), .ci(1'b1), .s(age0));
  vn_add #(24) u_age1 (.a(ev_t[1]), .b(~t), .ci(1'b1), .s(age1));
  assign fresh = {2'b00,                                             // edges: i0 and i1 only
                  ev_v[1] & ~age1[23] & (ev_t[1] != t),
                  ev_v[0] & ~age0[23] & (ev_t[0] != t)};
  function hit(input [2:0] pin, input [2:0] ty, input [3:0] lv, input [3:0] fl,
               input [3:0] fr, input [3:0] pol);
    if (pin[2]) hit = (fl[pin[1:0]] == ty[0]);
    else case (ty)
        3'd0:    hit = ~lv[pin[1:0]];
        3'd1:    hit = lv[pin[1:0]];
        3'd2:    hit = fr[pin[1:0]] & pol[pin[1:0]];
        3'd3:    hit = fr[pin[1:0]] & ~pol[pin[1:0]];
        default: hit = fr[pin[1:0]];
      endcase
  endfunction
  wire       evA = hit(ir[26:24], ir[23:21], i_now, flags, fresh, ev_p);
  wire       evB = hit(ir[20:18], ir[17:15], i_now, flags, fresh, ev_p);
  wire [2:0] evpin  = evA ? ir[26:24] : ir[20:18];
  wire [2:0] evtype = evA ? ir[23:21] : ir[17:15];
  wire       evedge = ~evpin[2] & (evtype > 3'd1);
  wire [23:0] evtime = evedge ? ev_t[evpin[1:0]] : {now, 6'd0};

  // ---- serial datapath -------------------------------------------------------
  reg  [2:0] runlen;
  reg        runbit;
  wire       due    = c_stuff && (runlen == (c_lim5 ? 3'd5 : 3'd6));
  wire       sbitv  = c_same ? ~runbit : 1'b0;
  wire [3:0] otop   = (c_w == 2'd0) ? osr[7:4] : (c_w == 2'd1) ? osr[15:12] : osr[31:28];
  wire       obit_r = c_msb ? (c_x4 ? otop[0] : otop[3]) : osr[0];
  wire [2:0] onib   = c_msb ? otop[3:1] : osr[3:1];       // lanes 1-3 when four bits go out at once
  wire       due_o  = due;
  wire       skip   = due;                  // a stuff bit does not count as a loop pass
  wire       obit   = due_o ? sbitv : obit_r;
  wire       olvl   = (c_nrzi ? (obit ? o_lvl[0] : ~o_lvl[0]) : (obit ^ c_inv)) ^ at_outn;
  wire       shifts_out = at_out & ~at_outn;
  wire       o_starved = c_apull && (ocnt == 6'd0) && !due_o;

  wire [31:0] wmask   = (c_w == 2'd0) ? 32'h000000ff : (c_w == 2'd1) ? 32'h0000ffff : 32'hffffffff;

  // commit stage: what `in` sampled is consumed one cycle after the deadline
  reg        cm_in, cm_due;
  reg  [1:0] cm_pin;
  reg        lastraw, lastout;
  // the input line picks its tap from these while the instruction executes, and
  // has the level ready in the commit cycle
  assign     fine_frac = at_now ? 6'd0 : t_pl_d[5:0];
  assign     fine_zero = late;
  wire       cm_ok = cm_in & ~(c_usb & ~i_prev[0] & ~i_prev[1]);
  wire       raw  = (cm_pin == 2'd0 && c_fine) ? fine_bit : i_prev[cm_pin];
  wire       ibit = c_nrzi ? (raw == lastraw) : (raw ^ c_inv);

  wire       fire_at;
  wire       crc_step = c_crc & (c_src ? (cm_ok & ~cm_due) : (fire_at & shifts_out & ~due_o));
  wire       crc_bit  = c_src ? ibit : obit;
  wire       trk_step = c_src ? cm_ok : (fire_at & shifts_out);
  wire       trk_bit  = c_src ? ibit : obit;
  // A CRC step is applied one cycle after it is decided (crc_pend, cfb_q), so
  // that the deadline logic behind crc_step does not also drive 32 flops.  Reads
  // see crc_e, which includes a pending step: programs cannot tell the
  // difference, except that a change of polynomial or bit order in the cycle
  // right after a step applies to that step.
  reg        crc_pend, cfb_q;
  wire [31:0] crc_n   = c_msb ? ({crc[30:0], 1'b0} ^ (cfb_q ? poly : 32'd0))
                              : ({1'b0, crc[31:1]} ^ (cfb_q ? poly : 32'd0));
  wire [31:0] crc_e   = crc_pend ? crc_n : crc;
  wire [31:0] crc_al  = !c_msb ? crc_e : (c_w == 2'd0) ? {24'd0, crc_e[31:24]}
                                       : (c_w == 2'd1) ? {16'd0, crc_e[31:16]} : crc_e;
  wire [31:0] crc_out = (c_cinv ? ~crc_al : crc_al) & wmask;
  wire [3:0]  inib    = {i_prev[3:1] ^ {3{c_inv}}, ibit};
  wire [31:0] isr_4   = c_msb ? {isr[27:0], inib}
                              : (c_w == 2'd0) ? {24'd0, inib, isr[7:4]}
                              : (c_w == 2'd1) ? {16'd0, inib, isr[15:4]} : {inib, isr[31:4]};
  wire [31:0] isr_1   = c_msb ? {isr[30:0], ibit}
                              : (c_w == 2'd0) ? {24'd0, ibit, isr[7:1]}
                              : (c_w == 2'd1) ? {16'd0, ibit, isr[15:1]} : {ibit, isr[31:1]};
  wire [31:0] isr_n   = c_x4 ? isr_4 : isr_1;
  wire [5:0]  icnt_n  = icnt + (c_x4 ? 6'd4 : 6'd1);

  // ---- branch conditions -----------------------------------------------------
  reg cond;
  always @*
    case (ir[26:22])
      5'd0:  cond = 1'b1;
      5'd1:  cond = (c == 16'd0);
      5'd2:  cond = (x == 24'd0);
      5'd3:  cond = (y == 24'd0);
      5'd4:  cond = i_now[0];
      5'd5:  cond = i_now[1];
      5'd6:  cond = i_now[2];
      5'd7:  cond = i_now[3];
      5'd8:  cond = tx_empty;
      5'd9:  cond = c_peer ? px_full : rx_full;
      5'd10: cond = ((isr & wmask) == crc_out);
      5'd11: cond = st_stuff;
      5'd12: cond = st_late;
      5'd13: cond = lastb;
      5'd14: cond = st_mm;
      5'd15: cond = (ocnt == 6'd0);
      5'd16: cond = flags[0];
      5'd17: cond = flags[1];
      5'd18: cond = flags[2];
      5'd19: cond = flags[3];
      5'd20: cond = (x[15:0] == y[15:0]);
      5'd21: cond = due;
      5'd22: cond = ~(i_now[0] | i_now[1]);   // single-ended zero
      5'd23: cond = x[23];                    // x is negative
      5'd24: cond = obit_r;                   // the next bit to go out
      default: cond = 1'b0;
    endcase
  wire jeq = ((isr[7:0] ^ ir[26:19]) & ir[18:11]) == 8'd0;

  // ---- ALU -------------------------------------------------------------------
  // sixteen readable registers, as one flat bus so both read ports see every change
  wire [511:0] regs = {32'd0, 32'd0, {8'd0, t}, crc_out, 32'd0, 32'd0, isr, {8'd0, ctl},
                       {10'd0, p[3]}, {10'd0, p[2]}, {10'd0, p[1]}, {10'd0, p[0]},
                       osr, {8'd0, y}, {8'd0, x}, {16'd0, c}};
  wire [3:0]  dsel = ir[25:22];
  wire [31:0] srcv = regs[{ir[21:18], 5'd0} +: 32];
  wire [31:0] dstv = regs[{dsel, 5'd0} +: 32];
  wire [31:0] opb  = ir[14] ? {{18{ir[13]}}, ir[13:0]} : srcv;
  reg  [31:0] alu;
  wire        asub = ir[16];                // add 01, sub 10
  wire [23:0] asum;
  vn_add #(24) u_alu_add (.a(dstv[23:0]), .b(opb[23:0] ^ {24{asub}}), .ci(asub), .s(asum));
  always @*
    case (ir[17:15])
      3'd0: alu = opb;
      3'd1, 3'd2: alu = {8'd0, asum};
      3'd3: alu = dstv & opb;
      3'd4: alu = dstv | opb;
      3'd5: alu = dstv ^ opb;
      3'd6: alu = dstv >> 1;
      default: alu = dstv << 1;
    endcase
  wire [31:0] wval = (op == D_LDI) ? {10'd0, ir[21:0]} : alu;
  wire        regwr = exec & is_dat & (op == D_LDI || op == D_ALU);
  wire        ctlwr = (exec & is_dat & (op == D_CTL)) | (regwr & (dsel == 4'd8));

  // ---- sequencing ------------------------------------------------------------
  assign fire_at = exec & is_at & due_now & ~(shifts_out & o_starved);
  wire tmo  = ir[19] & due_now;
  reg        done;                          // instruction completes this cycle
  reg  [7:0] npc;
  wire [7:0] pc1 = pc + 8'd1;
  always @* begin
    done = 1'b0;
    npc  = pc1;
    if (exec) begin
      if (is_at) begin
        done = fire_at;
        if (at_loop && (skip || c != 16'd0)) npc = ir[7:0];
      end else if (is_br)
        case (br)
          B_JMP:   begin done = 1'b1; if (cond ^ ir[21]) npc = ir[7:0]; end
          B_WAIT:  begin done = evA | tmo; if (!evA) npc = ir[7:0]; end
          B_WAITE: begin done = evA | evB; if (!evA) npc = ir[7:0]; end
          B_JEQ:   begin done = 1'b1; if (jeq ^ ir[10]) npc = ir[7:0]; end
          B_CALL:  begin done = 1'b1; npc = ir[7:0]; end
          B_RET:   begin done = 1'b1; npc = link; end
          B_FLAG:  done = 1'b1;
          default: done = ir[26];           // sync; halt never completes
        endcase
      else
        done = (op == D_PULL) ? (~tx_empty | ~ir[25]) : 1'b1;
    end
  end
  wire halting = (exec & is_br & br == B_SYS & ~ir[26]) | (fire_at & late & c_strict);
  wire is_ld = exec & is_dat & (op == D_LD);
  wire is_st = exec & is_dat & (op == D_ST);

  // while an instruction waits, memory is free: use it to keep the TX queue full
  // An `at` whose deadline is two or more cycles away cannot finish in this
  // cycle.  That is known a cycle ahead (far_q), so who gets the memory port
  // does not wait for the deadline arithmetic: while the deadline is near, the
  // next instruction is read every cycle (a read that turns out early is simply
  // repeated), and while it is far, `feed` and the host have the port.
  reg  far_q;
  // The same for an `at` arriving from memory, without arithmetic on the memory
  // output: right after an `at` fired on time, T's whole part is one less than
  // `now`, so an `at` with a delta of 3 or more cycles cannot fire in its first
  // execute cycle.  (A 10 Mbit/s Ethernet half bit is exactly 3 cycles.)
  reg  ontime_q;
  // Only the time operands that need no adder are judged here; for `+pK+N` the
  // flag comes a cycle later, from the comparison itself.
  reg  long_f;
  always @*
    case (dfield_f[7:6])
      2'b00: long_f = (dfield_f[5:2] != 4'd0) | (dfield_f[1:0] == 2'b11);
      2'b01: long_f = dfield_f[5] | (dfield_f[4:3] == 2'b11);
      2'b10: long_f = ~dfield_f[0] & ((pshr_f[21:8] != 14'd0) | (pshr_f[7:6] == 2'b11));   // not `at now`
      default: long_f = 1'b0;
    endcase
  wire far_f = (state == S_FETCH) & run & ontime_q & ~mem_dout[31] & long_f;
  // the same holds for `wait` with a timeout: its next address depends only on
  // the event, so the read can be made every cycle while the deadline is near.
  // (A read in a cycle that halts is harmless.)
  wire timed = is_at | (is_br & (br == B_WAIT) & ir[19]);
  // done_nt is `done` for untimed instructions, written without the deadline
  // terms, so that the memory port of an untimed instruction does not wait for them
  reg  done_nt;
  always @* begin
    done_nt = 1'b0;
    if (is_br)
      case (br)
        B_WAIT:  done_nt = evA;
        B_WAITE: done_nt = evA | evB;
        B_JMP, B_JEQ, B_CALL, B_RET, B_FLAG: done_nt = 1'b1;
        default: done_nt = ir[26];
      endcase
    else if (!is_at)
      done_nt = (op == D_PULL) ? (~tx_empty | ~ir[25]) : 1'b1;
  end
  // An `out` with nothing to send cannot complete, however late it is.  It must not
  // read ahead: the host, and `feed` with the very word it waits for, need the port.
  wire starved = is_at & shifts_out & o_starved;
  wire fetch = timed ? ((~far_q & ~starved) | (is_br & evA)) : (exec & done_nt);   // an event ends a wait at any time
  // The port is also free while the instruction read in the previous cycle is
  // being taken in, so `feed` gets a slot per instruction even if none waits.
  wire feed = c_feed & ((exec & ~fetch & ~is_ld & ~is_st) | ((state == S_FETCH) & run))
              & ~tx_full & ~tx_feed & (y != 24'd0);

  always @* begin
    mem_en = 1'b0; mem_we = 1'b0; mem_addr = {2'b00, npc}; mem_bm = 4'hf;
    mem_din = ir[24] ? isr : {4{isr[7:0]}};
    if (state == S_MEM) begin
      mem_en = 1'b1; mem_addr = {2'b00, pc};
    end else if (is_ld | is_st) begin
      mem_en = 1'b1; mem_we = is_st; mem_addr = x[11:2];
      if (!ir[24]) mem_bm = 4'b0001 << x[1:0];
    end else if (exec & fetch) mem_en = 1'b1;
    else if (feed) begin
      mem_en = 1'b1; mem_addr = x[11:2];
    end
    else if (state == S_HALT && run && !st_halted) begin
      mem_en = 1'b1; mem_addr = {2'b00, entry};
    end
  end

  // `push` names its queue; autopush (which never comes in an execute cycle) uses ctl
  wire q_full   = (exec ? ir[24] : c_peer) ? px_full : rx_full;

  // FIFO refill in the gaps between instructions
  wire do_pull  = exec & is_dat & (op == D_PULL) & ~tx_empty;
  wire refill   = run & (state != S_HALT) & (state != S_MEM) & c_apull & (ocnt == 6'd0)
                  & ~tx_empty & ~(exec & is_dat);
  assign tx_pop = do_pull | refill;

  // ---- clock recovery --------------------------------------------------------
  // An edge on i0 should fall midway between two samples.  Reduce its phase
  // modulo P0 and nudge T by a fraction of the error.
  reg        pd_v;
  reg [23:0] pd_e;
  wire [23:0] pd_p = {2'd0, p[0]};
  wire        ev0  = c_fine ? fine_ev : ce[0];
  wire [23:0] ev0t = c_fine ? fine_t : {now_m1, 6'd32};
  wire        pd_ok = pd_v & ~pd_e[23] & (pd_e < pd_p);
  wire [23:0] pd_c  = pd_e - {1'b0, pd_p[23:1]};
  wire [23:0] pd_adj = (c_gain == 2'd0) ? pd_c : (c_gain == 2'd1) ? {pd_c[23], pd_c[23:1]}
                     : (c_gain == 2'd2) ? {{2{pd_c[23]}}, pd_c[23:2]} : {{3{pd_c[23]}}, pd_c[23:3]};

  assign status = {st_halted, state, 13'd0, 3'd0, lastb, st_ovf, st_mm, st_stuff, st_late, pc};
  assign dbg_t = t;

  // while waiting, T never falls more than 2^16 cycles behind, so that
  // "newer than T" keeps its meaning however long the wire stays idle
  wire [17:0] dn_age = now - t[23:6];
  wire drag = (state == S_EXEC) & ~done & ~dn_age[17] & dn_age[16];
  wire        t_adv  = fire_at | (exec & is_br & br == B_WAIT & ~evA & tmo);
  wire [23:0] t_base = t_adv ? tn : t;
  // with clock recovery: t + delta + correction as one carry-save sum, in parallel
  wire [23:0] k_s  = t ^ delta ^ pd_adj;
  wire [23:0] k_c  = (t & delta) | (t & pd_adj) | (delta & pd_adj);
  wire [23:0] k_sum, t_pl_a;
  vn_add #(24) u_kd (.a(k_s), .b({k_c[22:0], 1'b0}), .ci(1'b0), .s(k_sum));
  vn_add #(24) u_ta (.a(t), .b(pd_adj), .ci(1'b0), .s(t_pl_a));
  wire [23:0] t_dp = at_now ? {now, 6'd0} + pd_adj : k_sum;
  wire [23:0] t_trk = t_adv ? t_dp : t_pl_a;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      state <= S_HALT; pc <= 8'd0; link <= 8'd0; ir <= 32'd0;
      osr <= 32'd0; isr <= 32'd0; crc <= 32'd0; crc_pend <= 1'b0; cfb_q <= 1'b0; poly <= 32'd0;
      c <= 16'd0; x <= 24'd0; y <= 24'd0; t <= 24'd0; ctl <= 24'd0;
      p[0] <= 22'd0; p[1] <= 22'd0; p[2] <= 22'd0; p[3] <= 22'd0;
      ocnt <= 6'd0; icnt <= 6'd0;
      st_late <= 1'b0; st_stuff <= 1'b0; st_mm <= 1'b0; st_ovf <= 1'b0; st_halted <= 1'b0;
      lastb <= 1'b0; lastraw <= 1'b1; lastout <= 1'b1;
      runlen <= 3'd0; runbit <= 1'b0; ldsel <= 2'd0;
      cm_in <= 1'b0; cm_due <= 1'b0; cm_pin <= 2'd0;
      o_lvl <= 4'hf; o_frac <= 6'd0; o_oe <= 4'd0; b_lvl <= 3'b111; b_oe <= 1'b0;
      ev_v <= 4'd0; ev_p <= 4'd0; ev_old <= 4'd0;
      ev_t[0] <= 24'd0; ev_t[1] <= 24'd0; ev_t[2] <= 24'd0; ev_t[3] <= 24'd0;
      flag_set <= 4'd0; flag_clr <= 4'd0;
      rx_push <= 1'b0; rx_peer <= 1'b0; rx_data <= 32'd0; tx_feed <= 1'b0;
      pd_v <= 1'b0; pd_e <= 24'd0; far_q <= 1'b0; ontime_q <= 1'b0;
    end else begin
      // two or more cycles to go, and T is not being moved by clock recovery
      ontime_q <= fire_at & ~late & ~(c_track & pd_ok);
      far_q <= ((exec & timed & ~done & dn[17] & ~(&dn)) | far_f) & ~(c_track & pd_ok);
      rx_push  <= 1'b0;
      flag_set <= 4'd0;
      flag_clr <= 4'd0;
      cm_in    <= 1'b0;

      // --- state
      case (state)
        S_HALT: if (run && !st_halted) begin
            state <= S_FETCH; pc <= entry; t <= {now, 6'd0};
            o_lvl <= 4'hf; o_oe <= 4'd0; b_lvl <= 3'b111; b_oe <= 1'b0; ctl <= 24'd0; ocnt <= 6'd0; icnt <= 6'd0; ev_v <= 4'd0;
          end
        S_FETCH: begin ir <= mem_dout; state <= S_EXEC; end
        S_EXEC: if (is_ld | is_st) begin state <= S_MEM; pc <= pc1; end
                else if (done) begin state <= S_FETCH; pc <= npc; end
        S_MEM: state <= S_FETCH;
      endcase
      if (halting) st_halted <= 1'b1;
      if (!run) st_halted <= 1'b0;

      // --- T
      t <= t_base;
      if (state == S_HALT) t <= {now, 6'd0};
      if (drag) t[23:6] <= t[23:6] + 18'd1;
      if (c_track & (state != S_HALT) & pd_ok) t <= t_trk;     // a start must not inherit the last program's edge
      if (exec && is_br && ((br == B_WAIT && evA && ir[20]) ||
                            (br == B_WAITE && done && ir[14]))) t <= evtime;
      if (exec && is_br && br == B_SYS && ir[26]) t <= {now, 6'd0} + delta;
      if (do_pull && ir[24]) t <= {now, 6'd0};

      // --- timed pin action
      if (fire_at) begin
        if (late && !c_track) st_late <= 1'b1;
        o_frac <= frac;
        if (at_dir) begin
          o_oe <= (o_oe & ~at_mask) | (at_val & at_mask);
          if (at_mask[0]) b_oe <= at_val[0] & c_x4;     // the bus pins turn with o0, in x4 mode only
        end else o_lvl <= (o_lvl & ~at_mask) | (at_val & at_mask);
        if (at_out) begin
          o_lvl[0] <= olvl;
          if (c_diff) o_lvl[1] <= ~olvl;
          if (c_x4) b_lvl <= onib ^ {3{c_inv ^ at_outn}};
        end
        if (shifts_out) begin
          lastout <= obit;
          if (!due_o) begin
            if (c_x4) begin
              osr  <= c_msb ? {osr[27:0], 4'd0} : {4'd0, osr[31:4]};
              ocnt <= (ocnt[5:2] != 4'd0) ? ocnt - 6'd4 : 6'd0;
            end else begin
              osr  <= c_msb ? {osr[30:0], 1'b0} : {1'b0, osr[31:1]};
              if (ocnt != 6'd0) ocnt <= ocnt - 6'd1;
            end
          end
        end
        cm_in   <= at_in;
        cm_due  <= due;
        cm_pin  <= at_ipin;
        if (at_loop && !skip && c != 16'd0) c <= c - 16'd1;
      end

      // stopping beats everything above: let go of every pin
      if (halting || !run) begin
        state <= S_HALT;
        o_oe  <= 4'd0;
        o_lvl <= 4'hf;
        b_oe  <= 1'b0;
        b_lvl <= 3'b111;
      end

      // --- commit of `in`
      if (cm_ok) begin
        lastraw <= raw;
        lastb   <= ibit;
        if (ibit != lastout) st_mm <= 1'b1;
        if (cm_due & c_src) begin
          if (ibit != sbitv) st_stuff <= 1'b1;
        end else begin
          isr  <= isr_n;
          icnt <= icnt_n;
          if (c_apush && icnt_n == width) begin
            icnt <= 6'd0; rx_push <= ~q_full; rx_peer <= c_peer; rx_data <= isr_n & wmask;
            if (q_full) st_ovf <= 1'b1;
          end
        end
      end
      crc <= crc_e; crc_pend <= crc_step; cfb_q <= crc_bit ^ (c_msb ? crc_e[31] : crc_e[0]);
      if (trk_step) begin
        runbit <= trk_bit;
        if (c_same) runlen <= (trk_bit == runbit && runlen != 3'd0) ? runlen + 3'd1 : 3'd1;
        else        runlen <= trk_bit ? runlen + 3'd1 : 3'd0;
      end

      // --- FIFO and register writes
      if (tx_pop) begin osr <= tx_data; ocnt <= width; end
      if (exec && is_br && br == B_CALL) link <= pc1;
      if (exec && is_br && br == B_FLAG) begin flag_set <= ir[26:23]; flag_clr <= ir[22:19]; end
      if (exec && is_dat && op == D_PUSH) begin
        rx_push <= ~q_full; rx_peer <= ir[24];
        if (q_full) st_ovf <= 1'b1;
        rx_data <= srcv;
        if (ir[25]) begin isr <= 32'd0; icnt <= 6'd0; end
      end
      if (regwr)
        case (dsel)
          4'd0: c <= wval[15:0];
          4'd1: x <= wval[23:0];
          4'd2: y <= wval[23:0];
          4'd3: begin osr <= wval; ocnt <= width; end
          4'd4: p[0] <= wval[21:0];
          4'd5: p[1] <= wval[21:0];
          4'd6: p[2] <= wval[21:0];
          4'd7: p[3] <= wval[21:0];
          4'd9: begin isr <= wval; icnt <= 6'd0; end
          4'd10: poly[31:16] <= wval[15:0];
          4'd11: poly[15:0] <= wval[15:0];
          4'd12: begin crc <= c_msb ? {32{wval[0]}} : wval; crc_pend <= 1'b0; end   // left-aligned registers start as all 0 or all 1
          4'd13: t <= wval[23:0];
          4'd14: begin st_late <= st_late & ~wval[0]; st_stuff <= st_stuff & ~wval[1];
                       st_mm <= st_mm & ~wval[2]; st_ovf <= st_ovf & ~wval[3]; end
          default: ;
        endcase
      if (ctlwr) begin                      // a new word; a new run and line state if the old mode had none
        ctl <= (op == D_CTL) ? ir[23:0] : wval[23:0]; icnt <= 6'd0;
        if (!c_stuff) runlen <= 3'd0;
        if (!c_nrzi) lastraw <= 1'b1;
      end
      tx_feed <= feed;
      if (feed) y <= y - 24'd1;
      if (feed || ((is_ld | is_st) && ir[25])) x <= x + ((feed | ir[24]) ? 24'd4 : 24'd1);
      if (state == S_MEM && ir[29:26] == D_LD) begin
        osr  <= ir[24] ? mem_dout : {24'd0, mem_dout[8*ldsel+:8]};
        ocnt <= width;
      end
      if (is_ld) ldsel <= x[1:0];
      if (clr_sticky) begin st_late <= 1'b0; st_stuff <= 1'b0; st_mm <= 1'b0; st_ovf <= 1'b0; end

      // --- edge store: newest edge per pin, forgotten after 2^15..2^16 cycles
      for (n = 0; n < 4; n = n + 1) begin
        if (epoch) begin
          ev_old[n] <= 1'b1;
          if (ev_old[n]) ev_v[n] <= 1'b0;
        end
        if (exec && is_br && done && evedge && evpin[1:0] == n[1:0] &&
            (br == B_WAIT && evA || br == B_WAITE)) ev_v[n] <= 1'b0;
        if (n == 0 && c_fine) begin
          if (fine_ev) begin ev_v[0] <= 1'b1; ev_old[0] <= 1'b0; ev_p[0] <= fine_pol; ev_t[0] <= fine_t; end
        end else if (ce[n]) begin
          ev_v[n] <= 1'b1; ev_old[n] <= 1'b0; ev_p[n] <= i_now[n]; ev_t[n] <= {now_m1, 6'd32};
        end
      end

      // --- phase detector
      if (c_track) begin
        if (ev0) begin pd_v <= 1'b1; pd_e <= ev0t - t; end
        else if (pd_ok) pd_v <= 1'b0;
        else if (pd_v) pd_e <= pd_e[23] ? pd_e + pd_p : pd_e - pd_p;
      end else pd_v <= 1'b0;
    end
`ifdef VN_PROPS
`include "engine_props.vh"
`endif
`ifdef VN_ISA
`include "isa_props.vh"
`endif
endmodule

// Kogge-Stone adder: log2(W) levels of carry instead of W.  Ripple-carry
// adders, which area-oriented synthesis prefers, do not meet 60 MHz at the
// slow corner (1.08 V, 125 C).
module vn_add #(parameter W = 24) (
    input  wire [W-1:0] a,
    input  wire [W-1:0] b,
    input  wire         ci,
    output wire [W-1:0] s
);
  // generate/propagate with the carry in folded into bit 0
  wire [W-1:0] p0 = a ^ b;
  reg  [W-1:0] g, p, gn, pn;
  integer d, i;
  always @* begin
    g = a & b;
    g[0] = g[0] | (p0[0] & ci);
    p = p0;
    for (d = 1; d < W; d = d * 2) begin
      gn = g; pn = p;
      for (i = d; i < W; i = i + 1) begin
        gn[i] = g[i] | (p[i] & g[i-d]);
        pn[i] = p[i] & p[i-d];
      end
      g = gn; p = pn;
    end
  end
  assign s = p0 ^ {g[W-2:0], ci};
endmodule
