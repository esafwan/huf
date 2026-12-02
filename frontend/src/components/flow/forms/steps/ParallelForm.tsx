import { FieldHint } from '../../FieldHint';
import { Input } from '../../../ui/input';
import { Label } from '../../../ui/label';
import { MoreOptions } from '../../frame/MoreOptions';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../../../ui/select';
import { type ActionFormProps, BranchRows, Section, str } from '../formKit';

export function ParallelForm({ nodeId, cfg, patch, f, Err, title }: ActionFormProps) {
  const join = str(cfg.join) || 'all';
  const onBranchError = str(cfg.on_branch_error) || 'fail';

  return (
    <Section title={title} hint="Connect one or more Branch paths from this step to run them at the same time.">
      <div>
        <Label htmlFor="parallel-join" size="sm">When to continue</Label>
        <Select value={join} onValueChange={(v) => patch({ join: v })}>
          <SelectTrigger id="parallel-join" data-testid={f('join')}>
            <SelectValue placeholder="Choose..." />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all" description="Wait until every branch succeeds (or stop on the first failure)." data-testid="flow-option-parallel-join-all">All branches finish</SelectItem>
            <SelectItem value="any" description="Continue as soon as the first branch succeeds." data-testid="flow-option-parallel-join-any">First branch to succeed</SelectItem>
            <SelectItem value="all_settled" description="Wait for all branches and keep both successes and errors." data-testid="flow-option-parallel-join-all-settled">Wait for all (collect errors)</SelectItem>
          </SelectContent>
        </Select>
        <FieldHint testId="flow-hint-parallel-join">Choose how this step joins its branches before moving to When done.</FieldHint>
        <Err field="join" />
      </div>
      <MoreOptions defaultOpen={false} testId="flow-more-options-parallel">
        <div>
          <Label htmlFor="parallel-max-calls" size="sm">Max concurrent branches</Label>
          <Input
            id="parallel-max-calls"
            data-testid={f('max_parallel_calls')}
            type="number"
            min={1}
            max={16}
            value={typeof cfg.max_parallel_calls === 'number' ? cfg.max_parallel_calls : ''}
            placeholder="4"
            onChange={(e) => {
              const n = parseInt(e.target.value, 10);
              patch({ max_parallel_calls: e.target.value === '' || Number.isNaN(n) ? undefined : n });
            }}
          />
          <FieldHint testId="flow-hint-parallel-max">Maximum number of branches running at once (1 to 16).</FieldHint>
          <Err field="max_parallel_calls" />
        </div>
        <div>
          <Label htmlFor="parallel-on-error" size="sm">If a branch fails</Label>
          <Select value={onBranchError} onValueChange={(v) => patch({ on_branch_error: v })}>
            <SelectTrigger id="parallel-on-error" data-testid={f('on_branch_error')}>
              <SelectValue placeholder="Choose..." />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="fail" description="Stop the parallel step on the first branch failure." data-testid="flow-option-parallel-error-fail">Stop the flow</SelectItem>
              <SelectItem value="continue" description="Record the error and let the remaining branches finish." data-testid="flow-option-parallel-error-continue">Keep going and collect errors</SelectItem>
            </SelectContent>
          </Select>
          <Err field="on_branch_error" />
        </div>
        <div>
          <Label htmlFor="parallel-timeout" size="sm">Branch timeout (seconds)</Label>
          <Input
            id="parallel-timeout"
            data-testid={f('branch_timeout_s')}
            type="number"
            min={1}
            step="any"
            value={typeof cfg.branch_timeout_s === 'number' ? cfg.branch_timeout_s : ''}
            placeholder="No limit"
            onChange={(e) => {
              const n = parseFloat(e.target.value);
              patch({ branch_timeout_s: e.target.value === '' || Number.isNaN(n) ? undefined : n });
            }}
          />
          <Err field="branch_timeout_s" />
        </div>
      </MoreOptions>
      <BranchRows nodeId={nodeId} cfgType="parallel" cfg={cfg} />
      <Err field="branch.branch" />
    </Section>
  );
}
