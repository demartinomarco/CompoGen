<script lang="ts">
  /**
   * @component
   * A panel for comparing generated diagrams against references and inspecting quality metrics.
   */
  import * as Card from "$lib/components/ui/card/index.js";
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Evaluation</Card.Title>
    <Card.Description>
      Compare generated diagrams against references and inspect quality metrics.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-6">
    <div
      class="rounded-md border border-dashed p-6 text-sm text-muted-foreground"
    >
      Evaluation controls and results will go here.
    </div>
  </Card.Content>
</Card.Root>
