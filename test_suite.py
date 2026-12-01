import time
import json
import math
import hashlib
import hmac
import urllib.parse
import sys
from typing import Dict, Any

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

class RocketPocketSimulator:
    def __init__(self):
        self.state = {
            "score": 100,
            "energy": 100,
            "maxEnergy": 100,
            "multitapLvl": 1,
            "energyLvl": 1,
            "passiveLvl": 0,
            "tapsCount": 0,
            "invitedCount": 0,
            "refEarnedTotal": 0,
            "lastSync": time.time(),
            "claimedTasks": {"task_start": True}
        }
        self.quests = [
            {"id": "task_start", "title": "Старт карьеры", "reward": 100, "check": lambda s: True},
            {"id": "task_taps_50", "title": "50 тапов", "reward": 300, "check": lambda s: s.get("tapsCount", 0) >= 50},
            {"id": "task_upgrade_1", "title": "Модуль в Цехе", "reward": 500, "check": lambda s: s.get("multitapLvl", 1) > 1 or s.get("energyLvl", 1) > 1 or s.get("passiveLvl", 0) > 0},
            {"id": "task_taps_200", "title": "200 тапов", "reward": 1000, "check": lambda s: s.get("tapsCount", 0) >= 200},
            {"id": "task_crew_1", "title": "Друг в Экипаж", "reward": 1500, "check": lambda s: s.get("invitedCount", 0) >= 1}
        ]

    def tap(self) -> bool:
        power = self.state["multitapLvl"]
        if self.state["energy"] < power:
            return False
        self.state["score"] += power
        self.state["energy"] -= power
        self.state["tapsCount"] += 1
        return True

    def recharge(self, seconds: int):
        # 2 energy per 1.2 sec = ~1.67 energy / sec
        gained = int(seconds * 1.67)
        self.state["energy"] = min(self.state["maxEnergy"], self.state["energy"] + gained)

    def buy_multitap(self) -> bool:
        cost = int(100 * math.pow(1.6, self.state["multitapLvl"] - 1))
        if self.state["score"] >= cost:
            self.state["score"] -= cost
            self.state["multitapLvl"] += 1
            return True
        return False

    def buy_energy(self) -> bool:
        cost = int(150 * math.pow(1.7, self.state["energyLvl"] - 1))
        if self.state["score"] >= cost:
            self.state["score"] -= cost
            self.state["energyLvl"] += 1
            self.state["maxEnergy"] += 100
            self.state["energy"] = self.state["maxEnergy"]
            return True
        return False

    def buy_passive(self) -> bool:
        cost = int(250 * math.pow(2.0, self.state["passiveLvl"]))
        if self.state["score"] >= cost:
            self.state["score"] -= cost
            self.state["passiveLvl"] += 1
            return True
        return False

    def claim_quest(self, quest_id: str) -> bool:
        if self.state["claimedTasks"].get(quest_id):
            return False # already claimed
        quest = next((q for q in self.quests if q["id"] == quest_id), None)
        if not quest:
            return False
        if not quest["check"](self.state):
            return False
        self.state["claimedTasks"][quest_id] = True
        self.state["score"] += quest["reward"]
        return True

    def simulate_offline(self, hours: float):
        sec = min(int(hours * 3600), 3 * 3600)
        earned = int(sec * (self.state["passiveLvl"] * 0.033))
        self.state["score"] += earned
        self.recharge(sec)
        return earned

def run_tests():
    print("=== STARTING AUTOMATED TEST SUITE ===")
    sim = RocketPocketSimulator()

    # TEST 1: Initial state & First Quest
    assert sim.state["score"] == 100
    assert sim.state["claimedTasks"]["task_start"] is True
    print("[PASS] Test 1: Initial state verified")

    # TEST 2: Tap & Energy Depletion
    for _ in range(50):
        sim.tap()
    assert sim.state["tapsCount"] == 50
    assert sim.state["energy"] == 50
    assert sim.state["score"] == 150
    print("[PASS] Test 2: 50 taps executed cleanly")

    # TEST 3: Claim 50 taps quest
    claimed = sim.claim_quest("task_taps_50")
    assert claimed is True
    assert sim.state["score"] == 450 # 150 + 300
    # Double-claim prevention
    claimed_again = sim.claim_quest("task_taps_50")
    assert claimed_again is False
    assert sim.state["score"] == 450
    print("[PASS] Test 3: Quest '50 taps' claimed and double-claim prevented")

    # TEST 4: Upgrades purchase
    bought_mt = sim.buy_multitap() # cost 100
    assert bought_mt is True
    assert sim.state["multitapLvl"] == 2
    assert sim.state["score"] == 350
    print("[PASS] Test 4: Multitap upgrade purchased")

    # TEST 5: Claim 'Upgrade installed' quest
    claimed_upg = sim.claim_quest("task_upgrade_1")
    assert claimed_upg is True
    assert sim.state["score"] == 850 # 350 + 500
    print("[PASS] Test 5: Quest 'Upgrade installed' claimed (+500)")

    # TEST 6: Buy Passive Miner & Test Offline Earnings (3 hours cap)
    sim.buy_passive() # cost 250 -> score 600
    assert sim.state["passiveLvl"] == 1
    offline_earned = sim.simulate_offline(5.0) # 5 hours passed, must cap at 3h
    assert offline_earned == int(10800 * 0.033) # 356
    assert sim.state["energy"] == sim.state["maxEnergy"] # fully recharged
    print(f"[PASS] Test 6: Offline earnings verified (capped at 3h: +{offline_earned} ⚡)")

    # TEST 7: Stress simulation of 5,000 rapid cycles
    for cycle in range(5000):
        if sim.state["energy"] >= sim.state["multitapLvl"]:
            sim.tap()
        else:
            sim.recharge(30)
        if sim.state["score"] > 2000 and sim.state["multitapLvl"] < 8:
            sim.buy_multitap()
        if sim.state["tapsCount"] >= 200:
            sim.claim_quest("task_taps_200")

    print(f"[PASS] Test 7: 5,000 game cycles stress-test completed without errors! Final Score: {sim.state['score']:,} ⚡")
    print("\n✅ ALL SIMULATOR & LOGIC TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    run_tests()
