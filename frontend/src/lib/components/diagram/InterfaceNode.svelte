<script lang="ts">
  import { Handle, Position, type NodeProps } from "@xyflow/svelte";

  let {
    data,
  }: NodeProps & {
    data: {
      label: string;
      horizontal?: boolean;
      provided: boolean;
      required: boolean;
    };
  } = $props();
</script>

<!-- Lollipop (provided) circle; a dashed ring marks an interface nobody provides. -->
<div class="relative size-[18px]" title={data.label}>
  <div
    class="size-full rounded-full border-2 bg-card {data.provided
      ? 'border-foreground/80'
      : 'border-dashed border-destructive'}"
  ></div>
  <span
    class="pointer-events-none absolute top-1/2 left-[24px] -translate-y-1/2 font-mono text-[10px] whitespace-nowrap text-muted-foreground"
  >
    {data.label}
  </span>
  <Handle
    type="target"
    position={data.horizontal ? Position.Left : Position.Top}
    class="!size-1 !min-w-0 !border-0 !bg-transparent"
  />
  <Handle
    type="source"
    position={data.horizontal ? Position.Right : Position.Bottom}
    class="!size-1 !min-w-0 !border-0 !bg-transparent"
  />
</div>
