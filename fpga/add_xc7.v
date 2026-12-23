// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Replaces vn_add of src/vn_engine.v: the same sum on the FPGA's carry chain.
module vn_add #(parameter W = 24) (
    input wire [W-1:0] a, input wire [W-1:0] b, input wire ci, output wire [W-1:0] s
);
  wire [W:0] r = {a, 1'b1} + {b, ci};
  assign s = r[W:1];
endmodule
