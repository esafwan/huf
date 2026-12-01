import { useEffect, useState } from 'react';
import { Loader2, Wrench } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { toast } from '@/lib/toast';
import {
  listToolEligibleFlows,
  updateFlowToolConfig,
  type FlowToolExecutionMode,
} from '@/services/flow_tool_exposure/flowToolExposureApi';

interface FlowToolExposureSectionProps {
  flowId: string;
  isLive: boolean;
}

export function FlowToolExposureSection({ flowId, isLive }: FlowToolExposureSectionProps) {
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exposeAsTool, setExposeAsTool] = useState(false);
  const [toolName, setToolName] = useState('');
  const [toolDescription, setToolDescription] = useState('');
  const [executionMode, setExecutionMode] = useState<FlowToolExecutionMode>('sync');
  const [inputSchemaText, setInputSchemaText] = useState('{"type": "object", "properties": {}}');
  const [outputSchemaText, setOutputSchemaText] = useState('{"type": "object", "properties": {}}');
  const [ineligibleReasons, setIneligibleReasons] = useState<string[]>([]);

  useEffect(() => {
    if (!flowId || !isLive) return;
    let cancelled = false;
    listToolEligibleFlows(true)
      .then((flows) => {
        if (cancelled) return;
        const match = flows.find((f) => f.flow_id === flowId || f.name === flowId);
        if (match) {
          setExposeAsTool(match.expose_as_tool);
          setToolName(match.tool_name || '');
          setToolDescription(match.tool_description || '');
          setExecutionMode(match.tool_execution_mode || 'sync');
          setInputSchemaText(JSON.stringify(match.tool_input_schema || { type: 'object', properties: {} }, null, 2));
          setOutputSchemaText(JSON.stringify(match.tool_output_schema || { type: 'object', properties: {} }, null, 2));
          setIneligibleReasons(match.ineligible_reasons || []);
        }
        setLoaded(true);
      })
      .catch(() => {
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [flowId, isLive]);

  const handleSaveToolConfig = async () => {
    setSaving(true);
    try {
      await updateFlowToolConfig({
        flow_id: flowId,
        expose_as_tool: exposeAsTool,
        tool_name: toolName.trim() || undefined,
        tool_description: toolDescription.trim() || undefined,
        tool_execution_mode: executionMode,
        tool_input_schema: inputSchemaText,
        tool_output_schema: outputSchemaText,
      });
      toast.success('Flow tool configuration saved');
    } catch (err) {
      toast.error('Failed to save flow tool configuration', {
        description: err instanceof Error ? err.message : 'Unknown error',
      });
    } finally {
      setSaving(false);
    }
  };

  if (!isLive) {
    return (
      <div className="mt-4 rounded-md border p-3 text-sm text-muted-foreground">
        Publish this flow as Active to configure exposing it as an Agent tool.
      </div>
    );
  }

  return (
    <div className="mt-4 space-y-3 rounded-md border p-3" data-testid="flow-settings-tool-exposure">
      <div className="flex items-start gap-2">
        <Checkbox
          id="expose-as-tool"
          data-testid="flow-settings-expose-as-tool"
          checked={exposeAsTool}
          disabled={!loaded || ineligibleReasons.length > 0}
          onCheckedChange={(checked) => setExposeAsTool(checked === true)}
          className="mt-0.5"
        />
        <div className="grid gap-1 leading-snug">
          <Label htmlFor="expose-as-tool" className="flex items-center gap-1.5 font-medium">
            <Wrench className="h-3.5 w-3.5" aria-hidden />
            Expose as Agent Tool
          </Label>
          <p className="text-sm text-muted-foreground">
            Allow Agents to bind and invoke this Manual flow as a typed tool.
          </p>
        </div>
      </div>

      {ineligibleReasons.length > 0 && (
        <p className="text-xs text-destructive" data-testid="flow-settings-tool-ineligible">
          Not eligible: {ineligibleReasons.join(' ')}
        </p>
      )}

      {exposeAsTool && (
        <div className="space-y-3 pt-1">
          <div className="grid gap-1.5">
            <Label htmlFor="flow-tool-name">Tool Name</Label>
            <Input
              id="flow-tool-name"
              data-testid="flow-settings-tool-name"
              value={toolName}
              onChange={(e) => setToolName(e.target.value)}
              placeholder={flowId}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="flow-tool-description">Tool Description</Label>
            <Textarea
              id="flow-tool-description"
              data-testid="flow-settings-tool-description"
              value={toolDescription}
              onChange={(e) => setToolDescription(e.target.value)}
              placeholder="Describe what this flow tool does for the Agent."
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="flow-tool-mode">Execution Mode</Label>
            <Select
              value={executionMode}
              onValueChange={(v) => setExecutionMode(v as FlowToolExecutionMode)}
            >
              <SelectTrigger id="flow-tool-mode" data-testid="flow-settings-tool-mode">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="sync">sync (wait for output)</SelectItem>
                <SelectItem value="async_handle">async_handle (enqueue & return handle)</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="flow-tool-input-schema">Tool Input Schema (JSON)</Label>
            <Textarea
              id="flow-tool-input-schema"
              data-testid="flow-settings-tool-input-schema"
              className="font-mono text-xs"
              value={inputSchemaText}
              onChange={(e) => setInputSchemaText(e.target.value)}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="flow-tool-output-schema">Tool Output Schema (JSON)</Label>
            <Textarea
              id="flow-tool-output-schema"
              data-testid="flow-settings-tool-output-schema"
              className="font-mono text-xs"
              value={outputSchemaText}
              onChange={(e) => setOutputSchemaText(e.target.value)}
            />
          </div>
        </div>
      )}

      <div className="flex justify-end">
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={handleSaveToolConfig}
          disabled={!loaded || saving || (exposeAsTool && ineligibleReasons.length > 0)}
          data-testid="flow-settings-save-tool-config"
        >
          {saving && <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />}
          Save tool settings
        </Button>
      </div>
    </div>
  );
}
