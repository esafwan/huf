import { Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Button } from './ui/button';
import { usePermissions } from '../contexts/PermissionsContext';

export function AgentPromptsHeaderActions() {
  const navigate = useNavigate();
  const { hufRole } = usePermissions();

  const handleNewPrompt = () => {
    navigate('/prompts/new');
  };

  if (hufRole !== 'Huf Admin') {
    return null;
  }

  return (
    <Button variant="display" onClick={handleNewPrompt} size="sm">
      <Plus className="w-4 h-4 mr-2" />
      New agent prompt
    </Button>
  );
}
