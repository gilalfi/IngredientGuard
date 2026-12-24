<script lang="ts">
  export let grade: string;
  export let score: number;
</script>

<div class="grade-badge" data-grade={grade} data-testid="grade-badge" aria-label="grade {grade} score {score}">
  <div class="grade">{grade}</div>
  <div class="score">{score}</div>
  <div class="scale">/100</div>
</div>

<style>
  .grade-badge {
    display: grid;
    grid-template-columns: auto auto auto;
    align-items: baseline;
    gap: 8px;
    padding: 12px 18px;
    border-radius: 12px;
    background: #f1f5f9;
    color: #0f172a;
    width: fit-content;
    border: 1px solid #e2e8f0;
  }
  .grade-badge[data-grade="A"] { background: #dcfce7; border-color: #86efac; }
  .grade-badge[data-grade="B"] { background: #ecfccb; border-color: #bef264; }
  .grade-badge[data-grade="C"] { background: #fef9c3; border-color: #fde047; }
  .grade-badge[data-grade="D"] { background: #ffedd5; border-color: #fdba74; }
  .grade-badge[data-grade="E"] { background: #fee2e2; border-color: #fca5a5; }
  .grade { font-size: 28px; font-weight: 700; }
  .score { font-size: 22px; font-weight: 600; }
  .scale { font-size: 12px; color: #475569; }
</style>
