"""A scripted stand-in for the language model, for tests without a key. It plays the model's part (so it may
name tools, as the model does after reading tools/list); it is not part of the chat service."""
import json
import re
import uuid

from mandi_desk import numbers


class FakeModel:
    model = "fake"

    async def complete(self, messages: list, tools: list) -> dict:
        offered = {t["function"]["name"] for t in tools}
        last = messages[-1]
        if last["role"] == "tool":
            res = json.loads(last["content"])
            call, view = res["call"], res["result"]
            if view.get("answer") is None:
                text = "The data cannot answer that as asked: " + view.get("reason", view.get("error", ""))
            else:
                nums = [f for f in view["facts"] if isinstance(f["value"], (int, float))][:3]
                text = "; ".join(f"{f['label']}: {numbers.fmt_value(f)} [{call}{f['id']}]" for f in nums) + "."
            return {"choices": [{"message": {"role": "assistant", "content": text}}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "_latency_ms": 0}
        q = last["content"]
        ql = q.casefold()
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", q)]
        if any(w in ql for w in ("quote", "driver", "transporter", "trip")):
            name, args = "check_trip_quote", {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon",
                                               "quantity_qtl": 20, "trip_cost_rs": nums[0] if nums else 1400,
                                               "date_from": "2026-12-05", "date_to": "2026-12-11",
                                               "min_winning_days": 3}
        elif any(w in ql for w in ("truck", "plan", "where should")):
            name, args = "plan_trucks", {"commodity": "Onion", "origin": "Lasalgaon",
                                         "quantity_qtl": next((n for n in nums if n >= 20), 160), "variety": "Red"}
            if "one" in ql:
                args["max_trucks_per_mandi"] = 1
            cap = re.search(r"(\d+)\s*(?:qtl|quintal)s?\s*trucks?", ql)
            if cap:
                args["truck_capacity_qtl"] = float(cap.group(1))
        elif "arriv" in ql:
            name, args = "dataset_info", {}
        elif "compare" in ql or "most" in ql:
            name, args = "compare_prices", {"commodity": "Tomato" if "tomato" in ql else "Onion",
                                            "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 5}
        else:
            name, args = "get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"}
        assert name in offered, f"{name} was not discovered"
        tc = {"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
              "function": {"name": name, "arguments": json.dumps(args)}}
        return {"choices": [{"message": {"role": "assistant", "content": "Checking the data.", "tool_calls": [tc]}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "_latency_ms": 0}
