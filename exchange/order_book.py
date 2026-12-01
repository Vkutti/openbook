from exchange.enums import Side, OrderStatus, OrderType
from exchange.trade import Trade


class OrderBook:
    """Single-symbol limit order book."""

    def __init__(self, symbol):
        self.symbol = symbol
        self.order_book = {
            Side.BUY: {},
            Side.SELL: {},
        }
        self.trade_history = []
        self.recent_prices = []
        self.current_volume = 0

    def add_order_to_book(self, order):
        side_book = self.order_book[order.side]
        if order.price not in side_book:
            side_book[order.price] = []
        side_book[order.price].append(order)

    def get_best_price(self, order):
        if order.side == Side.BUY:
            sell_book = self.order_book[Side.SELL]
            if not sell_book:
                return None
            return min(sell_book.keys())

        buy_book = self.order_book[Side.BUY]
        if not buy_book:
            return None
        return max(buy_book.keys())

    def get_best_bid(self):
        buy_book = self.order_book[Side.BUY]
        if not buy_book:
            return None
        return max(buy_book.keys())

    def get_best_ask(self):
        sell_book = self.order_book[Side.SELL]
        if not sell_book:
            return None
        return min(sell_book.keys())

    def get_last_trade_price(self):
        if not self.trade_history:
            return None
        return self.trade_history[-1].price

    def get_spread(self):
        bid = self.get_best_bid()
        ask = self.get_best_ask()
        if bid is None or ask is None:
            return None
        return ask - bid

    def get_depth(self, side, levels=5):
        side_book = self.order_book[side]
        if not side_book:
            return []
        prices = sorted(side_book.keys(), reverse=(side == Side.BUY))
        out = []
        for price in prices[:levels]:
            qty = sum(o.remaining_quantity for o in side_book[price])
            out.append((price, qty))
        return out

    def _qty_at_or_better(self, side, price):
        total = 0
        side_book = self.order_book[side]
        for px, orders in side_book.items():
            if side == Side.BUY and px >= price:
                total += sum(o.remaining_quantity for o in orders)
            elif side == Side.SELL and px <= price:
                total += sum(o.remaining_quantity for o in orders)
        return total

    def find_clearing_price(self, reference=None):
        """Volume-maximizing uniform-price cross; None if no overlap."""
        bids = self.order_book[Side.BUY]
        asks = self.order_book[Side.SELL]
        if not bids or not asks:
            return None, 0
        candidates = sorted(set(bids.keys()) | set(asks.keys()))
        best_price = None
        best_vol = 0
        for price in candidates:
            matched = min(
                self._qty_at_or_better(Side.BUY, price),
                self._qty_at_or_better(Side.SELL, price),
            )
            if matched <= 0:
                continue
            if matched > best_vol:
                best_vol = matched
                best_price = price
            elif matched == best_vol and best_price is not None:
                if reference is not None:
                    if abs(price - reference) < abs(best_price - reference):
                        best_price = price
                else:
                    best_price = 0.5 * (best_price + price)
        if best_vol <= 0 or best_price is None:
            return None, 0
        return best_price, best_vol

    def execute_midpoint_cross(self, current_tick, tick_size=0.01):
        """Match best bid vs best ask at mid when the book is not locked/crossed."""
        bid = self.get_best_bid()
        ask = self.get_best_ask()
        if bid is None or ask is None:
            return [], None, 0
        if bid >= ask:
            clearing, volume = self.find_clearing_price(reference=0.5 * (bid + ask))
            if clearing is None or volume <= 0:
                return [], None, 0
            trades = self.execute_cross(clearing, current_tick, max_volume=volume)
            return trades, clearing, sum(t.quantity for t in trades)

        mid = round(0.5 * (bid + ask) / tick_size) * tick_size
        buy_orders = list(self.order_book[Side.BUY].get(bid, []))
        sell_orders = list(self.order_book[Side.SELL].get(ask, []))
        trades = []
        bi = 0
        si = 0
        while bi < len(buy_orders) and si < len(sell_orders):
            buy = buy_orders[bi]
            sell = sell_orders[si]
            if buy.remaining_quantity <= 0:
                bi += 1
                continue
            if sell.remaining_quantity <= 0:
                si += 1
                continue
            if buy.trader_id == sell.trader_id:
                si += 1
                continue
            qty = min(buy.remaining_quantity, sell.remaining_quantity)
            buyer_release = self._consume_buy_reservation(buy, qty)
            seller_release = self._consume_sell_reservation(sell, qty)
            buy.remaining_quantity -= qty
            sell.remaining_quantity -= qty
            trade = self.create_trade(
                buy, sell, mid, qty, current_tick, buyer_release, seller_release
            )
            self.trade_history.append(trade)
            self.recent_prices.append(trade.price)
            if len(self.recent_prices) > 1000:
                self.recent_prices.pop(0)
            self.current_volume += qty
            trades.append(trade)
            if buy.remaining_quantity == 0:
                buy.status = OrderStatus.FILLED
                bi += 1
            else:
                buy.status = OrderStatus.PARTIALLY_FILLED
            if sell.remaining_quantity == 0:
                sell.status = OrderStatus.FILLED
                si += 1
            else:
                sell.status = OrderStatus.PARTIALLY_FILLED

        for side in (Side.BUY, Side.SELL):
            side_book = self.order_book[side]
            for price in list(side_book.keys()):
                remaining = [o for o in side_book[price] if o.remaining_quantity > 0]
                if remaining:
                    side_book[price] = remaining
                else:
                    del side_book[price]

        return trades, mid, sum(t.quantity for t in trades)

    def execute_cross(self, clearing_price, current_tick, max_volume=None):
        """Match resting interest at a uniform clearing price (price-time)."""
        trades = []
        if clearing_price is None:
            return trades

        buy_prices = sorted(
            (p for p in self.order_book[Side.BUY] if p >= clearing_price),
            reverse=True,
        )
        sell_prices = sorted(
            p for p in self.order_book[Side.SELL] if p <= clearing_price
        )
        buy_orders = []
        for p in buy_prices:
            buy_orders.extend(self.order_book[Side.BUY][p])
        sell_orders = []
        for p in sell_prices:
            sell_orders.extend(self.order_book[Side.SELL][p])

        bi = 0
        si = 0
        filled = 0
        while bi < len(buy_orders) and si < len(sell_orders):
            if max_volume is not None and filled >= max_volume:
                break
            buy = buy_orders[bi]
            sell = sell_orders[si]
            if buy.remaining_quantity <= 0:
                bi += 1
                continue
            if sell.remaining_quantity <= 0:
                si += 1
                continue
            if buy.trader_id == sell.trader_id:
                si += 1
                continue

            qty = min(buy.remaining_quantity, sell.remaining_quantity)
            if max_volume is not None:
                qty = min(qty, max_volume - filled)
            if qty <= 0:
                break

            buyer_release = self._consume_buy_reservation(buy, qty)
            seller_release = self._consume_sell_reservation(sell, qty)
            buy.remaining_quantity -= qty
            sell.remaining_quantity -= qty
            filled += qty

            trade = self.create_trade(
                buy,
                sell,
                clearing_price,
                qty,
                current_tick,
                buyer_release,
                seller_release,
            )
            self.trade_history.append(trade)
            self.recent_prices.append(trade.price)
            if len(self.recent_prices) > 1000:
                self.recent_prices.pop(0)
            self.current_volume += qty
            trades.append(trade)

            if buy.remaining_quantity == 0:
                buy.status = OrderStatus.FILLED
                bi += 1
            else:
                buy.status = OrderStatus.PARTIALLY_FILLED
            if sell.remaining_quantity == 0:
                sell.status = OrderStatus.FILLED
                si += 1
            else:
                sell.status = OrderStatus.PARTIALLY_FILLED

        for side in (Side.BUY, Side.SELL):
            side_book = self.order_book[side]
            for price in list(side_book.keys()):
                remaining = [o for o in side_book[price] if o.remaining_quantity > 0]
                if remaining:
                    side_book[price] = remaining
                else:
                    del side_book[price]

        return trades

    def create_trade(
        self,
        order,
        other_order,
        price,
        quantity,
        current_tick,
        buyer_reservation_release=0.0,
        seller_shares_release=0,
    ):
        if order.side == Side.BUY:
            return Trade(
                order.trader_id,
                other_order.trader_id,
                price,
                quantity,
                current_tick,
                current_tick,
                buyer_reservation_release,
                seller_shares_release,
                symbol=self.symbol,
            )
        return Trade(
            other_order.trader_id,
            order.trader_id,
            price,
            quantity,
            current_tick,
            current_tick,
            buyer_reservation_release,
            seller_shares_release,
            symbol=self.symbol,
        )

    def _crosses(self, order, best_price):
        if order.type == OrderType.MARKET:
            if order.side == Side.BUY:
                if getattr(order, "reserved_cash", 0) > 0:
                    return order.price >= best_price
                return True
            if getattr(order, "reserved_shares", 0) > 0:
                return order.price <= best_price
            return True
        if order.side == Side.BUY:
            return order.price >= best_price
        return order.price <= best_price

    def _consume_buy_reservation(self, buy_order, trade_quantity):
        if buy_order.remaining_quantity <= 0 or buy_order.reserved_cash <= 0:
            return 0.0
        release = buy_order.reserved_cash * (trade_quantity / buy_order.remaining_quantity)
        buy_order.reserved_cash = max(0.0, buy_order.reserved_cash - release)
        return release

    def _consume_sell_reservation(self, sell_order, trade_quantity):
        if sell_order.reserved_shares <= 0:
            return 0
        release = min(trade_quantity, sell_order.reserved_shares)
        sell_order.reserved_shares -= release
        return release

    def check_match(self, order):
        best_price = self.get_best_price(order)
        if best_price is None:
            return False
        return self._crosses(order, best_price)

    def match_order(self, order, current_tick):
        trades = []
        cancelled = []

        while order.remaining_quantity > 0:
            best_price = self.get_best_price(order)
            if best_price is None:
                break
            if not self._crosses(order, best_price):
                break

            opposite_side = Side.SELL if order.side == Side.BUY else Side.BUY
            price_level = self.order_book[opposite_side][best_price]

            if not price_level:
                del self.order_book[opposite_side][best_price]
                continue

            resting_order = price_level[0]

            if resting_order.trader_id == order.trader_id:
                price_level.pop(0)
                resting_order.status = OrderStatus.CANCELLED
                cancelled.append(resting_order)
                if len(price_level) == 0:
                    del self.order_book[opposite_side][best_price]
                continue

            trade_quantity = min(order.remaining_quantity, resting_order.remaining_quantity)

            if order.side == Side.BUY:
                buy_order, sell_order = order, resting_order
            else:
                buy_order, sell_order = resting_order, order

            buyer_release = self._consume_buy_reservation(buy_order, trade_quantity)
            seller_release = self._consume_sell_reservation(sell_order, trade_quantity)

            order.remaining_quantity -= trade_quantity
            resting_order.remaining_quantity -= trade_quantity

            trade = self.create_trade(
                order,
                resting_order,
                best_price,
                trade_quantity,
                current_tick,
                buyer_release,
                seller_release,
            )
            self.trade_history.append(trade)
            self.recent_prices.append(trade.price)
            if len(self.recent_prices) > 1000:
                self.recent_prices.pop(0)
            self.current_volume += trade_quantity
            trades.append(trade)

            if resting_order.remaining_quantity == 0:
                resting_order.status = OrderStatus.FILLED
                price_level.pop(0)
                if len(price_level) == 0:
                    del self.order_book[opposite_side][best_price]
            else:
                resting_order.status = OrderStatus.PARTIALLY_FILLED

        if order.remaining_quantity == 0:
            order.status = OrderStatus.FILLED
        elif order.remaining_quantity < order.quantity:
            order.status = OrderStatus.PARTIALLY_FILLED
        # else leave NEW — submit_order promotes to OPEN if the limit rests

        return trades, cancelled

    def submit_order(self, order, current_tick, allow_match=True):
        trades = []
        cancelled = []

        if allow_match and self.check_match(order):
            trades, cancelled = self.match_order(order, current_tick)

        if order.type == OrderType.MARKET:
            if not allow_match:
                order.status = OrderStatus.CANCELLED
                cancelled.append(order)
                return trades, cancelled
            if order.remaining_quantity > 0:
                if order.remaining_quantity < order.quantity:
                    order.status = OrderStatus.PARTIALLY_FILLED
                else:
                    order.status = OrderStatus.CANCELLED
                cancelled.append(order)
            return trades, cancelled

        if order.remaining_quantity > 0:
            self.add_order_to_book(order)
            # Accepted resting interest is OPEN (not NEW)
            if order.status == OrderStatus.NEW:
                order.status = OrderStatus.OPEN

        return trades, cancelled

    def cancel_expired_orders(self, current_tick):
        cancelled = []
        for side in (Side.BUY, Side.SELL):
            side_book = self.order_book[side]
            for price in list(side_book.keys()):
                active_orders = []
                for order in side_book[price]:
                    if order.expiration_tick is None:
                        active_orders.append(order)
                        continue
                    if current_tick >= order.expiration_tick:
                        order.status = OrderStatus.CANCELLED
                        cancelled.append(order)
                    else:
                        active_orders.append(order)
                if active_orders:
                    side_book[price] = active_orders
                else:
                    del side_book[price]
        return cancelled

    def cancel_trader_orders(self, trader_id):
        cancelled = []
        for side in (Side.BUY, Side.SELL):
            side_book = self.order_book[side]
            for price in list(side_book.keys()):
                remaining_orders = []
                for order in side_book[price]:
                    if order.trader_id == trader_id:
                        order.status = OrderStatus.CANCELLED
                        cancelled.append(order)
                    else:
                        remaining_orders.append(order)
                if remaining_orders:
                    side_book[price] = remaining_orders
                else:
                    del side_book[price]
        return cancelled

    def cancel_order_by_id(self, trader_id, order_id):
        """Cancel a single resting order for trader_id matching order.id (int/str)."""
        if order_id is None or order_id == "":
            return []
        target = str(order_id)
        cancelled = []
        for side in (Side.BUY, Side.SELL):
            side_book = self.order_book[side]
            for price in list(side_book.keys()):
                remaining_orders = []
                for order in side_book[price]:
                    if order.trader_id == trader_id and str(getattr(order, "id", "")) == target:
                        order.status = OrderStatus.CANCELLED
                        cancelled.append(order)
                    else:
                        remaining_orders.append(order)
                if remaining_orders:
                    side_book[price] = remaining_orders
                else:
                    del side_book[price]
        return cancelled

    def clear(self):
        self.order_book = {Side.BUY: {}, Side.SELL: {}}
        self.trade_history = []
        self.recent_prices = []
        self.current_volume = 0
