import { Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { useIntegrationServicesContext } from '@/contexts/IntegrationServicesContext';
import { usePermissions } from '../../contexts/PermissionsContext';

export function IntegrationServicesHeaderActions() {
  const { onAddService } = useIntegrationServicesContext();
  const navigate = useNavigate();
  const { hasCapability } = usePermissions();

  return (
    <div className="flex items-center gap-2">
      <Button variant="outline" size="sm" onClick={() => navigate('/integrations')}>
        Integrations
      </Button>
      {hasCapability('system.integrations.manage') && (
      <Button variant="display" onClick={onAddService} size="sm">
        <Plus className="w-4 h-4 mr-2" />
        Add service
      </Button>
      )}
    </div>
  );
}
