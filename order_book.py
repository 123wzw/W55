import bisect
import time
from collections import defaultdict, OrderedDict
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple


@dataclass
class Order:
    order_id: str
    price: float
    quantity: int
    side: str  # 'BUY' or 'SELL'
    timestamp: float = field(default_factory=time.time)
    remaining_quantity: int = field(init=False)

    def __post_init__(self):
        self.remaining_quantity = self.quantity

    def is_buy(self) -> bool:
        return self.side == 'BUY'

    def is_filled(self) -> bool:
        return self.remaining_quantity <= 0


@dataclass
class Trade:
    trade_id: str
    buy_order_id: str
    sell_order_id: str
    price: float
    quantity: int
    timestamp: float = field(default_factory=time.time)


@dataclass
class PriceLevel:
    price: float
    orders: 'OrderedDict[str, Order]' = field(default_factory=OrderedDict)

    def add_order(self, order: Order):
        self.orders[order.order_id] = order

    def remove_order(self, order_id: str) -> Optional[Order]:
        return self.orders.pop(order_id, None)

    def get_first_order(self) -> Optional[Order]:
        if self.orders:
            return next(iter(self.orders.values()))
        return None

    def is_empty(self) -> bool:
        return len(self.orders) == 0

    def total_quantity(self) -> int:
        return sum(order.remaining_quantity for order in self.orders.values())


class OrderBook:
    def __init__(self):
        self._orders: Dict[str, Order] = {}
        self._price_to_level: Dict[Tuple[str, float], PriceLevel] = {}
        self._buy_prices: List[float] = []
        self._sell_prices: List[float] = []
        self._trades: List[Trade] = []
        self._trade_counter = 0

    def add_order(self, order_id: str, price: float, quantity: int, side: str) -> Tuple[Order, List[Trade]]:
        if order_id in self._orders:
            raise ValueError(f"Order {order_id} already exists")

        order = Order(order_id=order_id, price=price, quantity=quantity, side=side)
        self._orders[order_id] = order

        self._add_to_price_level(order)

        trades = self._match_orders()
        return order, trades

    def cancel_order(self, order_id: str) -> Optional[Order]:
        if order_id not in self._orders:
            return None

        order = self._orders[order_id]
        if order.is_filled():
            return None

        self._remove_from_price_level(order)
        del self._orders[order_id]
        return order

    def _add_to_price_level(self, order: Order):
        key = (order.side, order.price)
        if key not in self._price_to_level:
            level = PriceLevel(price=order.price)
            self._price_to_level[key] = level
            prices = self._buy_prices if order.is_buy() else self._sell_prices
            if order.is_buy():
                neg_prices = [-p for p in prices]
                idx = bisect.bisect_left(neg_prices, -order.price)
                prices.insert(idx, order.price)
            else:
                bisect.insort(prices, order.price)
        self._price_to_level[key].add_order(order)

    def _remove_from_price_level(self, order: Order):
        key = (order.side, order.price)
        if key in self._price_to_level:
            level = self._price_to_level[key]
            level.remove_order(order.order_id)
            if level.is_empty():
                del self._price_to_level[key]
                prices = self._buy_prices if order.is_buy() else self._sell_prices
                if order.is_buy():
                    neg_prices = [-p for p in prices]
                    idx = bisect.bisect_left(neg_prices, -order.price)
                else:
                    idx = bisect.bisect_left(prices, order.price)
                if idx < len(prices) and prices[idx] == order.price:
                    prices.pop(idx)

    def _match_orders(self) -> List[Trade]:
        trades = []

        while self._buy_prices and self._sell_prices:
            best_buy_price = self._buy_prices[0]
            best_sell_price = self._sell_prices[0]

            if best_buy_price < best_sell_price:
                break

            buy_level = self._price_to_level.get(('BUY', best_buy_price))
            sell_level = self._price_to_level.get(('SELL', best_sell_price))

            if not buy_level or buy_level.is_empty():
                self._buy_prices.pop(0)
                if ('BUY', best_buy_price) in self._price_to_level:
                    del self._price_to_level[('BUY', best_buy_price)]
                continue

            if not sell_level or sell_level.is_empty():
                self._sell_prices.pop(0)
                if ('SELL', best_sell_price) in self._price_to_level:
                    del self._price_to_level[('SELL', best_sell_price)]
                continue

            buy_order = buy_level.get_first_order()
            sell_order = sell_level.get_first_order()

            if not buy_order or not sell_order:
                break

            trade_quantity = min(buy_order.remaining_quantity, sell_order.remaining_quantity)
            trade_price = sell_order.price if buy_order.timestamp >= sell_order.timestamp else buy_order.price

            buy_order.remaining_quantity -= trade_quantity
            sell_order.remaining_quantity -= trade_quantity

            self._trade_counter += 1
            trade = Trade(
                trade_id=f"T{self._trade_counter:08d}",
                buy_order_id=buy_order.order_id,
                sell_order_id=sell_order.order_id,
                price=trade_price,
                quantity=trade_quantity
            )
            trades.append(trade)
            self._trades.append(trade)

            if buy_order.is_filled():
                buy_level.remove_order(buy_order.order_id)
                del self._orders[buy_order.order_id]
                if buy_level.is_empty():
                    self._buy_prices.pop(0)
                    del self._price_to_level[('BUY', best_buy_price)]

            if sell_order.is_filled():
                sell_level.remove_order(sell_order.order_id)
                del self._orders[sell_order.order_id]
                if sell_level.is_empty():
                    self._sell_prices.pop(0)
                    del self._price_to_level[('SELL', best_sell_price)]

        return trades

    def get_order(self, order_id: str) -> Optional[Order]:
        return self._orders.get(order_id)

    def get_all_orders(self) -> List[Order]:
        return list(self._orders.values())

    def get_trades(self) -> List[Trade]:
        return list(self._trades)

    def get_order_book_snapshot(self) -> Dict[str, List[Dict]]:
        buys = []
        for price in self._buy_prices:
            level = self._price_to_level.get(('BUY', price))
            if level and not level.is_empty():
                buys.append({"price": price, "quantity": level.total_quantity()})

        sells = []
        for price in self._sell_prices:
            level = self._price_to_level.get(('SELL', price))
            if level and not level.is_empty():
                sells.append({"price": price, "quantity": level.total_quantity()})

        return {"buys": buys, "sells": sells}

    def get_internal_state_size(self) -> Dict[str, int]:
        return {
            "orders": len(self._orders),
            "price_levels": len(self._price_to_level),
            "buy_prices": len(self._buy_prices),
            "sell_prices": len(self._sell_prices),
        }
