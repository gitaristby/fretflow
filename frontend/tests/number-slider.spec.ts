// The numeric field reveals a range control on focus; dragging it emits a
// plain numeric string, and the optional sliderMax caps only the range bound.

import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import NumberSlider from "@/components/NumberSlider.vue";

function wheel(target: HTMLElement, deltaY: number): WheelEvent {
  const event = new WheelEvent("wheel", {
    deltaY,
    bubbles: true,
    cancelable: true,
  });
  target.dispatchEvent(event);
  return event;
}

describe("NumberSlider", () => {
  it("shows the slider on focus and keeps it while focus stays inside", async () => {
    const wrapper = mount(NumberSlider, {
      props: { modelValue: 120, min: 20, max: 300, sliderLabel: "Tempo" },
    });
    const input = wrapper.find('input[type="number"]');
    const range = wrapper.find('input[type="range"]');

    expect(range.attributes("hidden")).toBeDefined();

    await input.trigger("focusin");
    expect(range.attributes("hidden")).toBeUndefined();
    expect(range.attributes("aria-label")).toBe("Tempo");

    await input.trigger("focusout", { relatedTarget: range.element });
    expect(range.attributes("hidden")).toBeUndefined();

    await input.trigger("focusout", { relatedTarget: document.body });
    expect(range.attributes("hidden")).toBeDefined();
  });

  it("writes typed and dragged values into the same model", async () => {
    const wrapper = mount(NumberSlider, {
      props: { modelValue: 120, min: 20, max: 300 },
    });
    const input = wrapper.find('input[type="number"]');
    const range = wrapper.find('input[type="range"]');

    await input.setValue("135");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["135"]);

    await input.trigger("focusin");
    await range.setValue("160");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["160"]);
  });

  it("caps the slider independently of the input maximum", async () => {
    const wrapper = mount(NumberSlider, {
      props: { modelValue: 300, min: 10, max: 300, sliderMax: 120 },
    });
    const range = wrapper.find('input[type="range"]');

    expect(range.attributes("max")).toBe("120");
    expect((range.element as HTMLInputElement).value).toBe("120");
    expect(
      (wrapper.find('input[type="number"]').element as HTMLInputElement).max,
    ).toBe("300");
  });

  it("changes a focused field with the wheel and ignores a blurred one", async () => {
    const wrapper = mount(NumberSlider, {
      props: { modelValue: 120, min: 20, max: 300, step: 5 },
      attachTo: document.body,
    });
    const input = wrapper.find('input[type="number"]');
    const element = input.element as HTMLInputElement;

    const blurred = wheel(element, -100);
    expect(blurred.defaultPrevented).toBe(false);
    expect(wrapper.emitted("update:modelValue")).toBeUndefined();

    element.focus();
    const wheeled = wheel(element, 100);
    expect(wheeled.defaultPrevented).toBe(true);
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["115"]);

    await wrapper.setProps({ modelValue: 300 });
    wheel(element, -100);
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["300"]);
    wrapper.unmount();
  });

  it("changes the slider with the wheel while the slider is focused", async () => {
    const wrapper = mount(NumberSlider, {
      props: { modelValue: 50, min: 0, max: 100, step: 10 },
      attachTo: document.body,
    });
    const input = wrapper.find('input[type="number"]');
    const range = wrapper.find('input[type="range"]');
    const rangeElement = range.element as HTMLInputElement;

    (input.element as HTMLInputElement).focus();
    await input.trigger("focusin");
    const overRange = wheel(rangeElement, -100);
    expect(overRange.defaultPrevented).toBe(false);
    expect(wrapper.emitted("update:modelValue")).toBeUndefined();

    rangeElement.focus();
    expect(document.activeElement).toBe(rangeElement);
    const wheeled = wheel(rangeElement, -100);
    expect(wheeled.defaultPrevented).toBe(true);
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["60"]);

    await wrapper.setProps({ modelValue: 100, max: 200, sliderMax: 100 });
    rangeElement.focus();
    wheel(rangeElement, -100);
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["100"]);
    wrapper.unmount();
  });
});
