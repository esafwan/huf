import { Button } from '@/components/ui/button';
import { Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { usePermissions } from '../contexts/PermissionsContext';

export function SSHConnectionsHeaderActions() {
  const navigate = useNavigate();
  const { hufRole } = usePermissions();

  const handleNewConnection = () => {
    navigate('/ssh-connections/new');
  };

  if (hufRole !== 'Huf Admin') {
    return null;
  }

  return (
    <Button variant="display" onClick={handleNewConnection}>
      <Plus className="mr-2 h-4 w-4" />
      New SSH connection
    </Button>
  );
}
