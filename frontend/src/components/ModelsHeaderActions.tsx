import { Plus } from 'lucide-react';
import { Button } from './ui/button';
import { useModels } from '../contexts/ModelsContext';
import { usePermissions } from '../contexts/PermissionsContext';

export function ModelsHeaderActions() {
  const { onAddModel } = useModels();
  const { hufRole } = usePermissions();

  if (hufRole !== 'Huf Admin') {
    return null;
  }

  return (
    <Button variant="display" onClick={onAddModel} size="sm">
      <Plus className="w-4 h-4 mr-2" />
      Add model
    </Button>
  );
}
