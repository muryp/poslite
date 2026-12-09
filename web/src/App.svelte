<script lang="ts">
  import { onMount } from "svelte";
  import NumericKeypad from "./lib/NumericKeypad.svelte";
  import { api, formatRupiah, type Device, type PaymentMethod, type Product, type Topping } from "./lib/api";

  let health = $state<"checking" | "ok" | "down">("checking");
  let error = $state("");
  let device = $state<Device | null>(null);
  let deviceName = $state("");
  let products = $state<Product[]>([]);
  let toppings = $state<Topping[]>([]);
  let methods = $state<PaymentMethod[]>([]);

  // Cash change helper (display only; the backend remains the authority for money).
  let field = $state<"due" | "received">("due");
  let due = $state("");
  let received = $state("");
  const change = $derived(Number(received || 0) - Number(due || 0));

  onMount(async () => {
    try {
      await api.health();
      health = "ok";
      const stored = localStorage.getItem("deviceId") ?? undefined;
      device = await api.registerDevice(stored);
      localStorage.setItem("deviceId", device.id);
      deviceName = device.name;
      [products, toppings, methods] = await Promise.all([api.products(), api.toppings(), api.paymentMethods()]);
    } catch (e) {
      health = "down";
      error = e instanceof Error ? e.message : String(e);
    }
  });

  async function saveName() {
    if (!device || !deviceName.trim()) return;
    try {
      device = await api.renameDevice({ ...device, name: deviceName.trim() });
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  }
</script>

<main class="mx-auto max-w-3xl space-y-5 p-4">
  <header class="flex flex-wrap items-center justify-between gap-2">
    <div>
      <h1 class="text-2xl font-bold">Serabi Ngampin No. 76</h1>
      <p class="text-sm text-stone-600">POS Lite</p>
    </div>
    <span class="rounded-full px-3 py-1 text-sm font-medium {health === 'ok' ? 'bg-green-100 text-green-800' : health === 'down' ? 'bg-red-100 text-red-800' : 'bg-stone-200'}">
      {health === "ok" ? "Server connected" : health === "down" ? "Server not reachable" : "Connecting…"}
    </span>
  </header>

  {#if error}
    <p class="rounded-xl bg-red-50 p-3 text-red-800" role="alert">{error}</p>
  {/if}

  {#if device}
    <section class="rounded-2xl bg-white p-4 shadow">
      <h2 class="mb-2 font-semibold">This device</h2>
      <div class="flex gap-2">
        <input class="min-w-0 flex-1 rounded-xl border border-stone-300 px-3 py-2" bind:value={deviceName} aria-label="Device name" />
        <button class="rounded-xl bg-stone-800 px-4 py-2 font-medium text-white" onclick={saveName}>Save</button>
      </div>
      <p class="mt-1 text-xs text-stone-500">ID {device.id}</p>
    </section>
  {/if}

  <section class="rounded-2xl bg-white p-4 shadow">
    <h2 class="mb-2 font-semibold">Products</h2>
    <ul class="divide-y divide-stone-100">
      {#each products as p (p.id)}
        <li class="flex items-center justify-between py-2">
          <span>
            {p.name}
            <span class="ml-1 rounded bg-stone-100 px-1.5 py-0.5 text-xs">{p.ownership === "OWN" ? "Own" : "Neighbour"}</span>
            {#if p.allows_toppings}<span class="ml-1 text-xs text-stone-500">toppings</span>{/if}
          </span>
          <span class={p.price === null ? "text-amber-700" : "font-medium"}>{p.price === null ? "Price not set" : formatRupiah(p.price)}</span>
        </li>
      {/each}
    </ul>
  </section>

  <section class="rounded-2xl bg-white p-4 shadow">
    <h2 class="mb-2 font-semibold">Serabi toppings</h2>
    <div class="flex flex-wrap gap-2">
      {#each toppings as t (t.id)}
        <span class="rounded-full bg-stone-100 px-3 py-1 text-sm">{t.name} +{formatRupiah(t.additional_price)}</span>
      {/each}
    </div>
  </section>

  <section class="rounded-2xl bg-white p-4 shadow">
    <h2 class="mb-2 font-semibold">Payment methods</h2>
    <div class="flex flex-wrap gap-2">
      {#each methods as m (m.id)}<span class="rounded-full bg-stone-100 px-3 py-1 text-sm">{m.name}</span>{/each}
    </div>
  </section>

  <section class="rounded-2xl bg-stone-100 p-4">
    <h2 class="mb-2 font-semibold">Cash change calculator</h2>
    <div class="mb-3 grid grid-cols-2 gap-2">
      <button class="rounded-xl p-3 text-left shadow {field === 'due' ? 'bg-white ring-2 ring-stone-800' : 'bg-stone-50'}" onclick={() => (field = "due")}>
        <div class="text-xs text-stone-500">Amount due</div>
        <div class="text-lg font-semibold">{formatRupiah(Number(due || 0))}</div>
      </button>
      <button class="rounded-xl p-3 text-left shadow {field === 'received' ? 'bg-white ring-2 ring-stone-800' : 'bg-stone-50'}" onclick={() => (field = "received")}>
        <div class="text-xs text-stone-500">Cash received</div>
        <div class="text-lg font-semibold">{formatRupiah(Number(received || 0))}</div>
      </button>
    </div>
    {#if field === "due"}<NumericKeypad bind:value={due} />{:else}<NumericKeypad bind:value={received} />{/if}
    <p class="mt-3 text-center text-lg font-semibold {change < 0 ? 'text-red-700' : 'text-green-800'}">
      {change < 0 ? "Still short" : "Change"}: {formatRupiah(Math.abs(change))}
    </p>
  </section>
</main>
