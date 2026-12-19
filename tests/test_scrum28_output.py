import unittest

from lighting_control.output import (
    DaliDeviceRange, DaliLogarithmicArcPowerMapper, DaliOutputBackend,
    LightingOutputManager, OutputMode, Pwm010VMapper,
    SimulatedDaliBus, SimulatedPwmOutput, SoftwareFadeController,
)
from lighting_control.sensors import NtcConfig, adc_to_temperature_c
from lighting_control.safety.supervisor import SafetySupervisor
from lighting_control.dali.controller import (DaliAddress, DaliAddressType, DaliDevice, DaliDimmingController)


class TestDaliArcPowerMapper(unittest.TestCase):
    def setUp(self):
        self.mapper = DaliLogarithmicArcPowerMapper()

    def test_off_is_arc_power_zero(self):
        self.assertEqual(self.mapper.map_percent(0), 0)

    def test_reference_levels(self):
        # Reference points from the nominal DALI logarithmic curve.
        self.assertEqual(self.mapper.map_percent(0.1), 1)
        self.assertEqual(self.mapper.map_percent(1.0), 85)
        self.assertEqual(self.mapper.map_percent(3.0), 126)
        self.assertEqual(self.mapper.map_percent(10.0), 170)
        self.assertEqual(self.mapper.map_percent(20.0), 195)
        self.assertEqual(self.mapper.map_percent(50.0), 229)
        self.assertEqual(self.mapper.map_percent(100.0), 254)

    def test_driver_physical_minimum_is_respected(self):
        self.assertEqual(self.mapper.map_percent(0.1, DaliDeviceRange(85, 254)), 85)
        self.assertEqual(self.mapper.map_percent(100, DaliDeviceRange(1, 220)), 220)

    def test_mapper_is_injectable_into_existing_dali_controller(self):
        bus = SimulatedDaliBus()
        device = DaliDevice("driver-a", DaliAddress(DaliAddressType.BROADCAST), 1, 254)
        controller = DaliDimmingController(bus, self.mapper)
        controller.register_device(device)
        result = controller.set_brightness("driver-a", 50)
        self.assertEqual(result.output["arc_power_level"], 229)
        self.assertTrue(result.output["command_sent"])

    def test_invalid_inputs_rejected(self):
        for value in (-1, 100.1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.mapper.map_percent(value)

    def test_arc_power_255_is_not_valid_output_level(self):
        with self.assertRaises(ValueError):
            self.mapper.nominal_output_pct(255)


class TestPwmAndOutputManager(unittest.TestCase):
    def test_pwm_mapper_12_bit(self):
        mapper = Pwm010VMapper(12)
        self.assertEqual(mapper.to_duty(0), 0)
        self.assertEqual(mapper.to_duty(50), 2048)
        self.assertEqual(mapper.to_duty(100), 4095)
        self.assertAlmostEqual(mapper.expected_analog_voltage(75), 7.5)

    def test_output_manager_selects_one_backend_only(self):
        pwm = SimulatedPwmOutput(Pwm010VMapper())
        bus = SimulatedDaliBus()
        dali = DaliOutputBackend(bus, DaliLogarithmicArcPowerMapper())
        manager = LightingOutputManager(OutputMode.PWM_0_10V, pwm_backend=pwm, dali_backend=dali)
        result = manager.apply_final_brightness(60)
        self.assertEqual(result.status, "SENT_UNVERIFIED")
        self.assertEqual(pwm.last_brightness_pct, 60)
        self.assertEqual(bus.frames, [])

    def test_dali_backend_uses_log_mapper(self):
        bus = SimulatedDaliBus()
        dali = DaliOutputBackend(bus, DaliLogarithmicArcPowerMapper())
        manager = LightingOutputManager(OutputMode.DALI, pwm_backend=SimulatedPwmOutput(Pwm010VMapper()), dali_backend=dali)
        manager.apply_final_brightness(50)
        self.assertEqual(bus.frames[-1][1], 229)

    def test_safety_decision_blocks_unauthorized_command(self):
        class Decision:
            requested_brightness_pct = 80
            final_brightness_pct = 80
            execution_authorized = False
            action = "HOLD"
        pwm = SimulatedPwmOutput(Pwm010VMapper())
        manager = LightingOutputManager(OutputMode.PWM_0_10V, pwm_backend=pwm)
        result = manager.apply_safety_decision(Decision())
        self.assertEqual(result.status, "BLOCKED_BY_SAFETY")
        self.assertEqual(pwm.last_brightness_pct, 0)

    def test_failed_dali_bus_is_reported(self):
        bus = SimulatedDaliBus()
        bus.available = False
        dali = DaliOutputBackend(bus, DaliLogarithmicArcPowerMapper())
        manager = LightingOutputManager(OutputMode.DALI, dali_backend=dali)
        result = manager.apply_final_brightness(30)
        self.assertEqual(result.status, "FAILED")
        self.assertFalse(result.command_sent)


    def test_real_safety_supervisor_derating_is_applied_before_output(self):
        supervisor = SafetySupervisor()
        decision = supervisor.evaluate(requested_brightness_pct=80, temperature_c=80,
                                       temperature_sensor_valid=True)
        pwm = SimulatedPwmOutput(Pwm010VMapper())
        manager = LightingOutputManager(OutputMode.PWM_0_10V, pwm_backend=pwm)
        result = manager.apply_safety_decision(decision)
        self.assertEqual(result.final_brightness_pct, 64)
        self.assertEqual(pwm.last_brightness_pct, 64)

    def test_real_safety_supervisor_shutdown_commands_zero(self):
        supervisor = SafetySupervisor()
        decision = supervisor.evaluate(requested_brightness_pct=80, temperature_c=91,
                                       temperature_sensor_valid=True)
        pwm = SimulatedPwmOutput(Pwm010VMapper())
        manager = LightingOutputManager(OutputMode.PWM_0_10V, pwm_backend=pwm)
        result = manager.apply_safety_decision(decision)
        self.assertEqual(result.final_brightness_pct, 0)
        self.assertEqual(pwm.last_brightness_pct, 0)


class TestSoftwareFade(unittest.TestCase):
    def test_four_second_fade_is_non_blocking_and_monotonic(self):
        fade = SoftwareFadeController(current_pct=0)
        fade.start(100, now_seconds=10, duration_seconds=4)
        self.assertEqual(fade.tick(10), 0)
        self.assertAlmostEqual(fade.tick(12), 50)
        self.assertEqual(fade.tick(14), 100)
        self.assertFalse(fade.active)

    def test_fade_down(self):
        fade = SoftwareFadeController(current_pct=80)
        fade.start(20, now_seconds=0, duration_seconds=3)
        self.assertAlmostEqual(fade.tick(1.5), 50)
        self.assertEqual(fade.tick(3), 20)


class TestNtcConversion(unittest.TestCase):
    def test_10k_beta3950_at_25c_is_near_room_reference(self):
        cfg = NtcConfig()
        # At 25 C, R_NTC = R_FIXED, hence ADC is approximately half-scale.
        self.assertAlmostEqual(adc_to_temperature_c(2048, cfg), 25.0, delta=0.2)

    def test_adc_rail_is_invalid(self):
        with self.assertRaises(ValueError):
            adc_to_temperature_c(0)
        with self.assertRaises(ValueError):
            adc_to_temperature_c(4095)


if __name__ == "__main__":
    unittest.main()
