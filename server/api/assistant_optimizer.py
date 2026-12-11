"""Tìm cấu hình theo ngân sách và các phép kiểm tra của PC Builder."""
from .builder import PSU_HEADROOM_WATTS, evaluate_components


MAX_CHOICES = 100_000


def select_compatible(pools, budget=None, scores=None, preferred_ids=()):
    """Tìm cấu hình rẻ nhất và cấu hình có điểm phù hợp cao nhất trong ngân sách."""
    roles = tuple(pools)
    if any(not pools[role] for role in roles):
        return "no_compatible_build", {}, None
    candidates = [sorted(pools[role], key=lambda row: (row["price"], row["id"])) for role in roles]
    scores = scores or {}
    minimum_left = [0] * (len(roles) + 1)
    maximum_score_left = [0] * (len(roles) + 1)
    maximum_matches_left = [0] * (len(roles) + 1)
    for index in reversed(range(len(roles))):
        minimum_left[index] = minimum_left[index + 1] + candidates[index][0]["price"]
        maximum_score_left[index] = maximum_score_left[index + 1] + max(
            scores.get(row["id"], 0) for row in candidates[index]
        )
        maximum_matches_left[index] = maximum_matches_left[index + 1] + any(
            row["id"] in preferred_ids for row in candidates[index]
        )

    lowest_price = float("inf")
    highest_rank = (-1, -1, -1, float("-inf"))
    cheapest, recommended, selected, used = {}, {}, {}, set()
    choices = 0

    def visit(index, total, score, matches):
        nonlocal lowest_price, highest_rank, cheapest, recommended, choices
        for row in candidates[index]:
            price = total + row["price"]
            lower_bound = price + minimum_left[index + 1]
            within_budget = budget is not None and lower_bound <= budget
            if lower_bound >= lowest_price and not within_budget:
                break
            pid = row["id"]
            next_score = score + scores.get(pid, 0)
            next_matches = matches + (pid in preferred_ids)
            possible_rank = (next_matches + maximum_matches_left[index + 1],
                             next_score + maximum_score_left[index + 1], 1, -lower_bound)
            if lower_bound >= lowest_price and possible_rank <= highest_rank:
                continue
            choices += 1
            if choices > MAX_CHOICES:
                return False
            if pid in used:
                continue
            role = roles[index]
            selected[role] = row
            used.add(pid)
            errors, _, unknown, min_psu = evaluate_components(selected)
            if not errors:
                if index + 1 == len(roles):
                    if not unknown:
                        if price < lowest_price:
                            lowest_price = price
                            cheapest = {key: item["id"] for key, item in selected.items()}
                        if within_budget:
                            wattage = (selected.get("psu", {}).get("wattage") or 0)
                            has_margin = wattage >= min_psu + PSU_HEADROOM_WATTS
                            rank = (next_matches, next_score, has_margin, -price)
                            if rank > highest_rank:
                                highest_rank = rank
                                recommended = {key: item["id"] for key, item in selected.items()}
                elif not visit(index + 1, price, next_score, next_matches):
                    return False
            used.remove(pid)
            del selected[role]
        return True

    if not visit(0, 0, 0, 0):
        return "search_limit", {}, None
    if not cheapest:
        return "no_compatible_build", {}, None
    return "found", recommended or cheapest, lowest_price
