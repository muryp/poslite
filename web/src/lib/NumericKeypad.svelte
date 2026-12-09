<script lang="ts">
  // Custom numeric keypad for cashier amounts: the Android on-screen keyboard never opens because
  // there is no <input>. A physical keyboard still works (digits, Backspace, Escape) once focused.
  let { value = $bindable(""), maxLength = 9 }: { value?: string; maxLength?: number } = $props();

  function press(d: string) {
    const next = (value + d).replace(/^0+(?=\d)/, "");
    if (next.length <= maxLength) value = next;
  }
  const back = () => (value = value.slice(0, -1));
  const clear = () => (value = "");

  function onKey(e: KeyboardEvent) {
    if (/^\d$/.test(e.key)) press(e.key);
    else if (e.key === "Backspace") back();
    else if (e.key === "Escape") clear();
    else return;
    e.preventDefault();
  }

  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "00", "0"];
</script>

<div class="grid grid-cols-3 gap-2 select-none" role="group" aria-label="Numeric keypad" tabindex="0" onkeydown={onKey}>
  {#each keys as k}
    <button type="button" class="h-14 rounded-xl bg-white text-xl font-semibold shadow active:bg-stone-200" onclick={() => press(k)}>{k}</button>
  {/each}
  <button type="button" class="h-14 rounded-xl bg-stone-200 text-xl shadow active:bg-stone-300" aria-label="Backspace" onclick={back}>⌫</button>
  <button type="button" class="col-span-3 h-12 rounded-xl bg-stone-300 font-semibold shadow active:bg-stone-400" onclick={clear}>Clear</button>
</div>
