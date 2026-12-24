/*
 * WCN7861/Peach 8 Mbps serial clock, used only by the PERI bring-up path.
 * Included at the end of annibale_bt_uart.c so it can reuse the mapped SE/GCC
 * and the tested command/clock helpers there.
 */
void
annibale_bt_uart_rfr_hold(bool hold)
{
	wr(se + SE_UART_MANUAL_RFR, hold ? ((1u << 31) | (1u << 1)) : 0u);
}

bool
annibale_bt_uart_set_baud_8m(void)
{
	vm_offset_t r = gcc + GCC_QUP2_S6_RCG;

	/* Stop only S (RX), wait for it to settle, drain and clear, as the verified flow does. */
	wr(se + SE_GENI_S_CMD_CTRL, CMD_CANCEL);
	us(2000);
	for (unsigned i = 0; i < 64 && (rd(se + SE_GENI_RX_FIFO_STATUS) & 0x1ffffff); i++) {
		(void)rd(se + SE_GENI_RX_FIFO);
	}
	wr(se + SE_GENI_S_IRQ_CLEAR, 0xffffffffu);
	rx_len = 0;
	if (rd(r) & 1) {
		bt_say("bt: stop: uart: previous s6 clock update is pending\n");
		return false;
	}
	/*
	 * SM8750 gcc_qupv3_wrap2_s6_clk_src: GPLL0_MAIN 600 MHz * 16/75 =
	 * 128 MHz; GENI divider 1 with 16x oversampling gives 8 Mbps.
	 */
	wr(r + 8, 16u);
	wr(r + 0xc, ~(75u - 16u) & 0xffffu);
	wr(r + 0x10, ~75u & 0xffffu);
	wr(r + 4, 1u | (1u << 8) | (2u << 12));
	wr(r, rd(r) | 3u);
	for (int i = 0; i < 500 && (rd(r) & 1); i++) {
		us(100);
	}
	if (rd(r) & 1) {
		bt_say("bt: stop: uart: s6 128 MHz clock update timed out (%#x)\n", rd(r));
		return false;
	}
	wr(se + SE_GENI_M_CLK_CFG, (1u << 4) | 1u);
	wr(se + SE_GENI_S_CLK_CFG, (1u << 4) | 1u);
	wr(se + SE_GENI_S_CMD0, UART_START_READ << OPCODE_SHIFT);
	se_hz = 128000000u;
	se_clock_select = 0;
	uart_oversampling = 16;
	current_baud = BT_BAUD_8M;
	bt_say("bt: uart: switched to %u baud (128 MHz GPLL0_MAIN * 16/75, div 1, RCG cmd=%#x cfg=%#x m=%#x n=%#x d=%#x clk=%#x)\n",
	    BT_BAUD_8M, rd(r), rd(r + 4), rd(r + 8), rd(r + 0xc), rd(r + 0x10), rd(se + SE_GENI_M_CLK_CFG));
	return true;
}
