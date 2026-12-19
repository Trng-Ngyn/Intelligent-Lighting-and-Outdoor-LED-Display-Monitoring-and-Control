"""Host-side integration scenarios for IoT Developer 2 Scrum 38.

These tests exercise the software decision/output path with simulated backends.
They are not Hardware-in-the-Loop (HIL) evidence and never claim physical light output.
"""
from datetime import datetime
import unittest

from lighting_control.output import (
    DaliLogarithmicArcPowerMapper,
    DaliOutputBackend,
    LightingOutputManager,
    OutputMode,
    Pwm010VMapper,
    SimulatedDaliBus,
    SimulatedPwmOutput,
    SoftwareFadeController,
)
from lighting_control.offline.fallback import OfflineFallbackManager
from lighting_control.safety.supervisor import SafetySupervisor
from lighting_control.thermal.engine import ThermalDeratingEngine


class TestScrum38IntegratedScenarios(unittest.TestCase):
    def setUp(self):
        self.pwm = SimulatedPwmOutput(Pwm010VMapper(12))
        self.output = LightingOutputManager(OutputMode.PWM_0_10V, pwm_backend=self.pwm)
        self.supervisor = SafetySupervisor()

    def test_web_mqtt_target_to_pwm_output_and_four_second_fade(self):
        # MQTT/Web Console payload validation is outside this host harness;
        # this starts at the validated brightness command boundary.
        decision = self.supervisor.evaluate(
            requested_brightness_pct=60,
            last_valid_brightness_pct=0,
            temperature_c=35,
            temperature_sensor_valid=True,
        )
        result = self.output.apply_safety_decision(decision)
        self.assertTrue(result.command_sent)
        self.assertEqual(result.final_brightness_pct, 60)
        self.assertEqual(self.pwm.last_duty, 2457)

        fade = SoftwareFadeController(current_pct=0)
        fade.start(result.final_brightness_pct, now_seconds=10, duration_seconds=4)
        self.assertAlmostEqual(fade.tick(12), 30)
        self.assertEqual(fade.tick(14), 60)
        self.assertFalse(fade.active)
        self.assertFalse(result.physical_output_verified)

    def test_thermal_derating_flows_through_safety_to_output(self):
        thermal = ThermalDeratingEngine()
        thermal_result = thermal.evaluate(80, 80, now_seconds=1, sensor_valid=True)
        decision = self.supervisor.evaluate(
            requested_brightness_pct=80,
            last_valid_brightness_pct=80,
            temperature_c=80,
            temperature_sensor_valid=True,
            thermal_derating=True,
            module_results=[thermal_result],
        )
        output_result = self.output.apply_safety_decision(decision)
        self.assertEqual(decision.final_brightness_pct, 64)
        self.assertEqual(output_result.final_brightness_pct, 64)
        self.assertEqual(self.pwm.last_brightness_pct, 64)

    def test_thermal_shutdown_flows_through_safety_to_off(self):
        thermal = ThermalDeratingEngine()
        thermal_result = thermal.evaluate(91, 80, now_seconds=1, sensor_valid=True)
        decision = self.supervisor.evaluate(
            requested_brightness_pct=80,
            last_valid_brightness_pct=80,
            temperature_c=91,
            temperature_sensor_valid=True,
            thermal_shutdown=True,
            module_results=[thermal_result],
        )
        output_result = self.output.apply_safety_decision(decision)
        self.assertEqual(decision.action, "SHUTDOWN")
        self.assertEqual(decision.final_brightness_pct, 0)
        self.assertEqual(output_result.final_brightness_pct, 0)
        self.assertEqual(self.pwm.last_brightness_pct, 0)

    def test_thermal_shutdown_requires_continuous_cool_recovery(self):
        thermal = ThermalDeratingEngine(recovery_seconds=300)
        thermal.evaluate(91, 80, now_seconds=0, sensor_valid=True)
        pending = thermal.evaluate(70, 80, now_seconds=100, sensor_valid=True)
        pending_decision = self.supervisor.evaluate(
            requested_brightness_pct=80,
            last_valid_brightness_pct=0,
            temperature_c=70,
            temperature_sensor_valid=True,
            thermal_recovery_pending=True,
            module_results=[pending],
        )
        self.assertEqual(pending_decision.final_brightness_pct, 0)
        self.assertEqual(pending_decision.action, "SHUTDOWN")

        recovered = thermal.evaluate(70, 80, now_seconds=400, sensor_valid=True)
        recovered_decision = self.supervisor.evaluate(
            requested_brightness_pct=80,
            last_valid_brightness_pct=0,
            temperature_c=70,
            temperature_sensor_valid=True,
            module_results=[recovered],
        )
        self.assertEqual(recovered_decision.final_brightness_pct, 80)
        self.assertTrue(recovered_decision.execution_authorized)

    def test_mqtt_loss_over_300_seconds_uses_local_schedule(self):
        fallback = OfflineFallbackManager(mqtt_timeout_seconds=300)
        offline_result = fallback.evaluate(
            mqtt_connected=False,
            mqtt_disconnected_seconds=301,
            local_time=datetime(2026, 12, 19, 2, 0),
            clock_valid=True,
            lux=100,
            sensor_valid=True,
            now_seconds=301,
        )
        decision = self.supervisor.evaluate(
            requested_brightness_pct=90,
            last_valid_brightness_pct=90,
            temperature_c=35,
            temperature_sensor_valid=True,
            mqtt_connected=False,
            mqtt_disconnected_seconds=301,
            local_schedule_valid=True,
            module_results=[offline_result],
        )
        output_result = self.output.apply_safety_decision(decision)
        self.assertEqual(decision.system_state, "OFFLINE_FALLBACK")
        self.assertEqual(decision.final_brightness_pct, 40)
        self.assertEqual(output_result.final_brightness_pct, 40)

    def test_offline_without_valid_clock_does_not_guess_schedule(self):
        fallback = OfflineFallbackManager(mqtt_timeout_seconds=300)
        offline_result = fallback.evaluate(
            mqtt_connected=False,
            mqtt_disconnected_seconds=301,
            local_time=None,
            clock_valid=False,
            lux=None,
            sensor_valid=False,
            now_seconds=301,
        )
        decision = self.supervisor.evaluate(
            requested_brightness_pct=90,
            last_valid_brightness_pct=35,
            temperature_c=35,
            temperature_sensor_valid=True,
            mqtt_connected=False,
            mqtt_disconnected_seconds=301,
            local_schedule_valid=False,
            rtc_valid=False,
            module_results=[offline_result],
        )
        self.assertEqual(decision.final_brightness_pct, 35)
        self.assertEqual(decision.action, "HOLD")
        self.assertFalse(decision.execution_authorized)

    def test_dali_backend_maps_target_but_does_not_claim_physical_verification(self):
        bus = SimulatedDaliBus()
        dali = DaliOutputBackend(bus, DaliLogarithmicArcPowerMapper())
        manager = LightingOutputManager(OutputMode.DALI, dali_backend=dali)
        decision = self.supervisor.evaluate(
            requested_brightness_pct=50,
            last_valid_brightness_pct=0,
            temperature_c=35,
            temperature_sensor_valid=True,
        )
        result = manager.apply_safety_decision(decision)
        self.assertTrue(result.command_sent)
        self.assertEqual(bus.frames[-1][1], 229)
        self.assertFalse(result.physical_output_verified)


if __name__ == "__main__":
    unittest.main()
