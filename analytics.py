def get_ball_color(ball: int) -> str:
    if ball == 49:
        return "Special49"  # GOLD (excluded from Red/Blue/Green)
    rem = ball % 3
    if rem == 1:
        return "Red"
    elif rem == 2:
        return "Blue"
    else:
        return "Green"


def analyze_draw(draw_id: str, balls: list[int]) -> dict:
    if len(balls) != 6:
        raise ValueError("A draw must have 6 balls.")

    total_sum = sum(balls)

    if total_sum <= 148:
        hilo = "Lo"
    elif total_sum <= 151:
        hilo = "Mid"
    else:
        hilo = "Hi"

    colors = [get_ball_color(b) for b in balls]
    counts = {
        "Red": colors.count("Red"),
        "Blue": colors.count("Blue"),
        "Green": colors.count("Green"),
        "Special49": colors.count("Special49"),
    }

    main_counts = {k: counts[k] for k in ("Red", "Blue", "Green")}
    max_count = max(main_counts.values())
    top_colors = [c for c, cnt in main_counts.items() if cnt == max_count]
    winning_color = top_colors[0] if len(top_colors) == 1 else "Draw"

    evens = sum(1 for b in balls if b % 2 == 0)
    odds = 6 - evens

    return {
        "draw_id": draw_id,
        "balls": balls,
        "ball_colors": colors,
        "sum": total_sum,
        "hilo": hilo,
        "color_counts": counts,
        "winning_color": winning_color,
        "even_count": evens,
        "odd_count": odds,
    }
