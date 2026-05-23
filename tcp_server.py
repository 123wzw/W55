import socket
import threading
import json
import logging
from order_book import OrderBook, Order, Trade
from snapshot_service import SnapshotService
from typing import Dict, Any

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('OrderBookServer')


class OrderBookServer:
    def __init__(self, host: str = '127.0.0.1', port: int = 8888,
                 redis_host: str = '127.0.0.1', redis_port: int = 6379,
                 snapshot_interval: float = 1.0, snapshot_channel: str = 'orderbook:snapshot'):
        self.host = host
        self.port = port
        self.order_book = OrderBook()
        self._lock = threading.Lock()
        self._running = False
        self._server_socket = None
        self._snapshot_service = SnapshotService(
            self.order_book,
            interval=snapshot_interval,
            redis_host=redis_host,
            redis_port=redis_port,
            channel=snapshot_channel,
            max_levels=10
        )

    def start(self):
        self._snapshot_service.start()
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.bind((self.host, self.port))
        self._server_socket.listen(5)
        self._running = True
        logger.info(f"Order book server started on {self.host}:{self.port}")

        try:
            while self._running:
                client_socket, addr = self._server_socket.accept()
                logger.info(f"New connection from {addr}")
                client_thread = threading.Thread(
                    target=self._handle_client,
                    args=(client_socket, addr)
                )
                client_thread.daemon = True
                client_thread.start()
        except KeyboardInterrupt:
            logger.info("Server stopping...")
        finally:
            self.stop()

    def stop(self):
        self._running = False
        self._snapshot_service.stop()
        if self._server_socket:
            self._server_socket.close()
        logger.info("Server stopped")

    def _handle_client(self, client_socket: socket.socket, addr):
        buffer = ''
        try:
            while True:
                data = client_socket.recv(4096).decode('utf-8')
                if not data:
                    break
                buffer += data
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    if line:
                        response = self._process_command(line)
                        client_socket.sendall((response + '\n').encode('utf-8'))
        except Exception as e:
            logger.error(f"Error handling client {addr}: {e}")
        finally:
            logger.info(f"Connection closed from {addr}")
            client_socket.close()

    def _process_command(self, command_line: str) -> str:
        try:
            command = json.loads(command_line)
            cmd_type = command.get('type', '').upper()

            with self._lock:
                if cmd_type == 'ADD_ORDER':
                    return self._handle_add_order(command)
                elif cmd_type == 'CANCEL_ORDER':
                    return self._handle_cancel_order(command)
                elif cmd_type == 'GET_ORDER':
                    return self._handle_get_order(command)
                elif cmd_type == 'GET_ORDER_BOOK':
                    return self._handle_get_order_book()
                elif cmd_type == 'GET_TRADES':
                    return self._handle_get_trades()
                elif cmd_type == 'GET_STATUS':
                    return self._handle_get_status()
                else:
                    return json.dumps({
                        'status': 'error',
                        'message': f'Unknown command type: {cmd_type}'
                    })
        except json.JSONDecodeError as e:
            return json.dumps({
                'status': 'error',
                'message': f'Invalid JSON: {str(e)}'
            })
        except Exception as e:
            logger.exception("Error processing command")
            return json.dumps({
                'status': 'error',
                'message': str(e)
            })

    def _handle_add_order(self, command: Dict[str, Any]) -> str:
        order_id = command.get('order_id')
        price = command.get('price')
        quantity = command.get('quantity')
        side = command.get('side', '').upper()

        if not order_id or price is None or not quantity or side not in ('BUY', 'SELL'):
            return json.dumps({
                'status': 'error',
                'message': 'Missing or invalid parameters. Required: order_id, price, quantity, side (BUY/SELL)'
            })

        try:
            price = float(price)
            quantity = int(quantity)
            order, trades = self.order_book.add_order(order_id, price, quantity, side)

            return json.dumps({
                'status': 'success',
                'order': {
                    'order_id': order.order_id,
                    'price': order.price,
                    'quantity': order.quantity,
                    'remaining_quantity': order.remaining_quantity,
                    'side': order.side,
                    'timestamp': order.timestamp
                },
                'trades': [
                    {
                        'trade_id': t.trade_id,
                        'buy_order_id': t.buy_order_id,
                        'sell_order_id': t.sell_order_id,
                        'price': t.price,
                        'quantity': t.quantity,
                        'timestamp': t.timestamp
                    }
                    for t in trades
                ]
            })
        except ValueError as e:
            return json.dumps({
                'status': 'error',
                'message': str(e)
            })

    def _handle_cancel_order(self, command: Dict[str, Any]) -> str:
        order_id = command.get('order_id')
        if not order_id:
            return json.dumps({
                'status': 'error',
                'message': 'Missing order_id'
            })

        cancelled_order = self.order_book.cancel_order(order_id)
        if cancelled_order:
            return json.dumps({
                'status': 'success',
                'message': f'Order {order_id} cancelled successfully',
                'cancelled_order': {
                    'order_id': cancelled_order.order_id,
                    'price': cancelled_order.price,
                    'remaining_quantity': cancelled_order.remaining_quantity,
                    'side': cancelled_order.side
                }
            })
        else:
            return json.dumps({
                'status': 'error',
                'message': f'Order {order_id} not found or already filled'
            })

    def _handle_get_order(self, command: Dict[str, Any]) -> str:
        order_id = command.get('order_id')
        if not order_id:
            return json.dumps({
                'status': 'error',
                'message': 'Missing order_id'
            })

        order = self.order_book.get_order(order_id)
        if order:
            return json.dumps({
                'status': 'success',
                'order': {
                    'order_id': order.order_id,
                    'price': order.price,
                    'quantity': order.quantity,
                    'remaining_quantity': order.remaining_quantity,
                    'side': order.side,
                    'timestamp': order.timestamp
                }
            })
        else:
            return json.dumps({
                'status': 'error',
                'message': f'Order {order_id} not found'
            })

    def _handle_get_order_book(self) -> str:
        snapshot = self.order_book.get_order_book_snapshot()
        return json.dumps({
            'status': 'success',
            'order_book': snapshot
        })

    def _handle_get_trades(self) -> str:
        trades = self.order_book.get_trades()
        return json.dumps({
            'status': 'success',
            'trades': [
                {
                    'trade_id': t.trade_id,
                    'buy_order_id': t.buy_order_id,
                    'sell_order_id': t.sell_order_id,
                    'price': t.price,
                    'quantity': t.quantity,
                    'timestamp': t.timestamp
                }
                for t in trades
            ]
        })

    def _handle_get_status(self) -> str:
        status = self.order_book.get_internal_state_size()
        return json.dumps({
            'status': 'success',
            'internal_state': status
        })


if __name__ == '__main__':
    server = OrderBookServer()
    server.start()
