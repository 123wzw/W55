from order_book import OrderBook
import sys


def test_memory_leak_fix():
    print("=" * 60)
    print("内存泄漏修复验证测试")
    print("=" * 60)

    book = OrderBook()

    print("\n[测试 1] 基础功能验证")
    order1, trades = book.add_order("B001", 100.0, 10, "BUY")
    assert order1.order_id == "B001"
    assert len(trades) == 0
    print("  ✓ 添加买单成功")

    order2, trades = book.add_order("S001", 100.0, 5, "SELL")
    assert len(trades) == 1
    assert trades[0].quantity == 5
    print("  ✓ 撮合成功")

    status = book.get_internal_state_size()
    print(f"  内部状态: {status}")
    assert status['orders'] == 1
    assert status['price_levels'] == 1

    print("\n[测试 2] 取消订单内存释放验证")
    book.add_order("B002", 99.0, 5, "BUY")
    book.add_order("S002", 101.0, 5, "SELL")
    status_before = book.get_internal_state_size()
    print(f"  取消前: {status_before}")
    assert status_before['orders'] == 3

    cancelled = book.cancel_order("B002")
    assert cancelled is not None
    assert cancelled.order_id == "B002"
    status_after = book.get_internal_state_size()
    print(f"  取消后: {status_after}")
    assert status_after['orders'] == 2
    assert status_after['price_levels'] == 2
    assert status_after['buy_prices'] == 1
    print("  ✓ 取消买单后内存正确释放")

    cancelled = book.cancel_order("S002")
    assert cancelled is not None
    status_after = book.get_internal_state_size()
    print(f"  取消卖单后: {status_after}")
    assert status_after['orders'] == 1
    assert status_after['price_levels'] == 1
    assert status_after['sell_prices'] == 0
    print("  ✓ 取消卖单后内存正确释放")

    print("\n[测试 3] 极端行情模拟 - 大量添加取消")
    initial_status = book.get_internal_state_size()
    print(f"  初始状态: {initial_status}")

    num_orders = 10000
    print(f"  执行 {num_orders} 次添加+取消操作...")

    for i in range(num_orders):
        price = 100.0 + i * 0.01
        bid_price = 90.0 + i * 0.01
        ask_price = 110.0 + i * 0.01

        book.add_order(f"T_B_{i}", bid_price, 1, "BUY")
        book.cancel_order(f"T_B_{i}")

        book.add_order(f"T_S_{i}", ask_price, 1, "SELL")
        book.cancel_order(f"T_S_{i}")

    final_status = book.get_internal_state_size()
    print(f"  最终状态: {final_status}")

    assert final_status['orders'] == initial_status['orders'], \
        f"内存泄漏！订单数从 {initial_status['orders']} 增加到 {final_status['orders']}"
    assert final_status['price_levels'] == initial_status['price_levels'], \
        f"内存泄漏！价格级别从 {initial_status['price_levels']} 增加到 {final_status['price_levels']}"
    assert final_status['buy_prices'] == initial_status['buy_prices'], \
        f"内存泄漏！买价列表从 {initial_status['buy_prices']} 增加到 {final_status['buy_prices']}"
    assert final_status['sell_prices'] == initial_status['sell_prices'], \
        f"内存泄漏！卖价列表从 {initial_status['sell_prices']} 增加到 {final_status['sell_prices']}"

    print("  ✓ 极端行情下无内存泄漏")

    print("\n[测试 4] 价格优先级验证")
    book2 = OrderBook()
    book2.add_order("B1", 100.0, 5, "BUY")
    book2.add_order("B2", 102.0, 5, "BUY")
    book2.add_order("B3", 101.0, 5, "BUY")

    snapshot = book2.get_order_book_snapshot()
    print(f"  买单排序: {[b['price'] for b in snapshot['buys']]}")
    assert snapshot['buys'][0]['price'] == 102.0
    assert snapshot['buys'][1]['price'] == 101.0
    assert snapshot['buys'][2]['price'] == 100.0
    print("  ✓ 买单价格从高到低排序正确")

    book2.add_order("S1", 105.0, 5, "SELL")
    book2.add_order("S2", 103.0, 5, "SELL")
    book2.add_order("S3", 104.0, 5, "SELL")

    snapshot = book2.get_order_book_snapshot()
    print(f"  卖单排序: {[s['price'] for s in snapshot['sells']]}")
    assert snapshot['sells'][0]['price'] == 103.0
    assert snapshot['sells'][1]['price'] == 104.0
    assert snapshot['sells'][2]['price'] == 105.0
    print("  ✓ 卖单价格从低到高排序正确")

    print("\n[测试 5] 时间优先级验证")
    import time
    book3 = OrderBook()
    book3.add_order("S_T1", 100.0, 3, "SELL")
    time.sleep(0.001)
    book3.add_order("S_T2", 100.0, 3, "SELL")

    order, trades = book3.add_order("B_T1", 100.0, 5, "BUY")
    print(f"  成交数量: {len(trades)}")
    assert len(trades) == 2
    assert trades[0].sell_order_id == 'S_T1'
    assert trades[0].quantity == 3
    assert trades[1].sell_order_id == 'S_T2'
    assert trades[1].quantity == 2
    print("  ✓ 同价位按时间先后顺序成交")

    print("\n" + "=" * 60)
    print("✓ 所有测试通过！内存泄漏已成功修复！")
    print("=" * 60)
    return True


if __name__ == '__main__':
    try:
        test_memory_leak_fix()
        sys.exit(0)
    except AssertionError as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
