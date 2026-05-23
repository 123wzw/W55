import socket
import json
import time
from typing import Dict, Any


class OrderBookClient:
    def __init__(self, host: str = '127.0.0.1', port: int = 8888):
        self.host = host
        self.port = port
        self.socket = None

    def connect(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.connect((self.host, self.port))

    def disconnect(self):
        if self.socket:
            self.socket.close()
            self.socket = None

    def _send_command(self, command: Dict[str, Any]) -> Dict[str, Any]:
        if not self.socket:
            raise ConnectionError("Not connected to server")
        message = json.dumps(command) + '\n'
        self.socket.sendall(message.encode('utf-8'))
        buffer = ''
        while '\n' not in buffer:
            data = self.socket.recv(4096).decode('utf-8')
            if not data:
                raise ConnectionError("Connection closed")
            buffer += data
        response_line = buffer.split('\n')[0]
        return json.loads(response_line)

    def add_order(self, order_id: str, price: float, quantity: int, side: str) -> Dict[str, Any]:
        return self._send_command({
            'type': 'ADD_ORDER',
            'order_id': order_id,
            'price': price,
            'quantity': quantity,
            'side': side
        })

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        return self._send_command({
            'type': 'CANCEL_ORDER',
            'order_id': order_id
        })

    def get_order(self, order_id: str) -> Dict[str, Any]:
        return self._send_command({
            'type': 'GET_ORDER',
            'order_id': order_id
        })

    def get_order_book(self) -> Dict[str, Any]:
        return self._send_command({
            'type': 'GET_ORDER_BOOK'
        })

    def get_trades(self) -> Dict[str, Any]:
        return self._send_command({
            'type': 'GET_TRADES'
        })

    def get_status(self) -> Dict[str, Any]:
        return self._send_command({
            'type': 'GET_STATUS'
        })


def run_tests():
    print("=" * 60)
    print("限价订单簿系统测试")
    print("=" * 60)

    client = OrderBookClient()

    try:
        print("\n[测试 1] 连接服务器...")
        client.connect()
        print("✓ 成功连接到服务器")

        print("\n[测试 2] 添加买单...")
        resp = client.add_order("B001", 100.0, 10, "BUY")
        print(f"  订单 B001: 价格 100, 数量 10, 买单")
        print(f"  响应: {resp['status']}")
        assert resp['status'] == 'success'

        print("\n[测试 3] 添加卖单...")
        resp = client.add_order("S001", 101.0, 5, "SELL")
        print(f"  订单 S001: 价格 101, 数量 5, 卖单")
        print(f"  响应: {resp['status']}")
        assert resp['status'] == 'success'

        print("\n[测试 4] 获取订单簿...")
        resp = client.get_order_book()
        assert resp['status'] == 'success'
        book = resp['order_book']
        print(f"  买单: {book['buys']}")
        print(f"  卖单: {book['sells']}")
        assert len(book['buys']) == 1
        assert len(book['sells']) == 1

        print("\n[测试 5] 添加价格匹配的卖单 - 测试撮合...")
        resp = client.add_order("S002", 100.0, 7, "SELL")
        print(f"  订单 S002: 价格 100, 数量 7, 卖单")
        print(f"  状态: {resp['status']}")
        print(f"  成交数量: {len(resp['trades'])}")
        if resp['trades']:
            for trade in resp['trades']:
                print(f"    成交: {trade['trade_id']}, 价格 {trade['price']}, 数量 {trade['quantity']}")
        assert resp['status'] == 'success'
        assert len(resp['trades']) == 1
        assert resp['trades'][0]['quantity'] == 7

        print("\n[测试 6] 验证订单簿变化...")
        resp = client.get_order_book()
        book = resp['order_book']
        print(f"  买单剩余: {book['buys']}")
        print(f"  卖单剩余: {book['sells']}")
        assert len(book['buys']) == 1
        assert book['buys'][0]['quantity'] == 3

        print("\n[测试 7] 测试价格优先 - 添加更高价买单...")
        resp = client.add_order("B002", 102.0, 8, "BUY")
        print(f"  订单 B002: 价格 102, 数量 8, 买单")
        print(f"  状态: {resp['status']}")
        print(f"  成交数量: {len(resp['trades'])}")
        if resp['trades']:
            for trade in resp['trades']:
                print(f"    成交: {trade['trade_id']}, 价格 {trade['price']}, 数量 {trade['quantity']}")
        assert resp['status'] == 'success'
        assert len(resp['trades']) == 1
        assert resp['trades'][0]['quantity'] == 5

        print("\n[测试 8] 验证订单簿...")
        resp = client.get_order_book()
        book = resp['order_book']
        print(f"  买单: {book['buys']}")
        print(f"  卖单: {book['sells']}")
        assert len(book['sells']) == 0

        print("\n[测试 9] 测试时间优先 - 添加多个同价位订单...")
        client.add_order("S003", 103.0, 4, "SELL")
        time.sleep(0.01)
        client.add_order("S004", 103.0, 6, "SELL")
        print(f"  添加 S003: 价格 103, 数量 4, 卖单 (先)")
        print(f"  添加 S004: 价格 103, 数量 6, 卖单 (后)")

        resp = client.add_order("B003", 103.0, 7, "BUY")
        print(f"  添加 B003: 价格 103, 数量 7, 买单")
        print(f"  成交数量: {len(resp['trades'])}")
        for i, trade in enumerate(resp['trades']):
            print(f"    成交 {i+1}: {trade['sell_order_id']}, 数量 {trade['quantity']}")
        assert len(resp['trades']) == 2
        assert resp['trades'][0]['sell_order_id'] == 'S003'
        assert resp['trades'][0]['quantity'] == 4
        assert resp['trades'][1]['sell_order_id'] == 'S004'
        assert resp['trades'][1]['quantity'] == 3

        print("\n[测试 10] 测试取消订单...")
        resp = client.add_order("B004", 99.0, 10, "BUY")
        print(f"  添加 B004: 价格 99, 数量 10, 买单")
        resp = client.cancel_order("B004")
        print(f"  取消 B004: {resp['status']}")
        assert resp['status'] == 'success'

        resp = client.get_order("B004")
        print(f"  查询已取消订单: {resp['status']}")
        assert resp['status'] == 'error'

        print("\n[测试 11] 获取所有成交记录...")
        resp = client.get_trades()
        print(f"  总成交数: {len(resp['trades'])}")
        for trade in resp['trades']:
            print(f"    {trade['trade_id']}: {trade['buy_order_id']} <-> {trade['sell_order_id']} @ {trade['price']} x {trade['quantity']}")
        assert len(resp['trades']) == 4

        print("\n" + "=" * 60)
        print("✓ 所有基础测试通过！")
        print("=" * 60)

        print("\n[测试 12] 内存泄漏验证 - 模拟极端行情...")
        initial_status = client.get_status()['internal_state']
        print(f"  初始状态: {initial_status}")

        num_orders = 1000
        print(f"  添加并取消 {num_orders} 个订单（价格剧烈波动）...")
        for i in range(num_orders):
            price = 100.0 + i * 0.1
            order_id = f"TST_B_{i}"
            client.add_order(order_id, price, 1, "BUY")
            client.cancel_order(order_id)

            price = 200.0 + i * 0.1
            order_id = f"TST_S_{i}"
            client.add_order(order_id, price, 1, "SELL")
            client.cancel_order(order_id)

        final_status = client.get_status()['internal_state']
        print(f"  最终状态: {final_status}")

        assert final_status['orders'] == 0, f"内存泄漏！仍有 {final_status['orders']} 个订单残留"
        assert final_status['price_levels'] == 0, f"内存泄漏！仍有 {final_status['price_levels']} 个价格级别残留"
        assert final_status['buy_prices'] == 0, f"内存泄漏！仍有 {final_status['buy_prices']} 个买价残留"
        assert final_status['sell_prices'] == 0, f"内存泄漏！仍有 {final_status['sell_prices']} 个卖价残留"

        print("  ✓ 内存已正确释放，无泄漏")

        print("\n" + "=" * 60)
        print("✓ 所有测试通过！内存泄漏已修复！")
        print("=" * 60)

    except ConnectionRefusedError:
        print("\n✗ 无法连接到服务器，请先启动服务器: python tcp_server.py")
    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
    finally:
        client.disconnect()


if __name__ == '__main__':
    run_tests()
