<script lang="ts">
  import { Handle, Position, type NodeProps } from "@xyflow/svelte";

  let { data }: NodeProps & { data: { label: string; horizontal?: boolean } } =
    $props();
</script>

<div
  class="relative flex h-11 items-center justify-center rounded-md border-2 border-foreground/70 bg-card px-6 text-center text-xs font-medium text-card-foreground shadow-sm"
  style="width: 100%;"
  title={data.label}
>
  <!-- UML component icon -->
  <span
    class="absolute top-1.5 right-1.5 h-3 w-2.5 rounded-[1px] border border-foreground/60"
  >
    <span
      class="absolute top-0.5 -left-1 h-0.5 w-1.5 border border-foreground/60 bg-card"
    ></span>
    <span
      class="absolute top-1.5 -left-1 h-0.5 w-1.5 border border-foreground/60 bg-card"
    ></span>
  </span>
  <span class="truncate">{data.label}</span>
  <Handle
    type="target"
    position={data.horizontal ? Position.Left : Position.Top}
  />
  <Handle
    type="source"
    position={data.horizontal ? Position.Right : Position.Bottom}
  />
</div>
