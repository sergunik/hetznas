#!/usr/bin/env python3
"""
Cloud NAS Auto-Deployer
Main orchestration script for automated Hetzner Cloud deployment
"""

import os
import sys
import time
import json
from dotenv import load_dotenv
from jinja2 import Environment, FileSystemLoader
import subprocess
from datetime import datetime
import logging
from hcloud import Client
from hcloud.images import Image
from hcloud.server_types import ServerType
from hcloud.locations import Location

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class CloudNASDeployer:
    """Main deployment orchestrator"""
    
    def __init__(self):
        load_dotenv()
        self.validate_environment()
        self.client = Client(token=os.getenv('HCLOUD_TOKEN'))
        self.new_server_id = None
        self.new_server_ip = None
        self.ssh_key_id = None
        self.ssh_private_key_path = f"/root/.ssh/{os.getenv('SSH_PRIVATE_KEY_FILENAME')}"
        
    def validate_environment(self):
        """Validate required environment variables"""
        required = ['HCLOUD_TOKEN', 'SERVER_TYPE', 'IMAGE', 'LOCATION', 'SSH_PRIVATE_KEY_FILENAME']
        missing = [var for var in required if not os.getenv(var)]
        if missing:
            raise EnvironmentError(f"Missing required variables: {', '.join(missing)}")
            
        logger.info("Environment validation passed")
    
    def render_template(self, template_name, **kwargs):
        """Render Jinja2 template"""
        try:
            if not os.path.isdir('templates'):
                raise FileNotFoundError(f"Templates directory not found: {os.path.abspath('templates')}")
            
            env = Environment(loader=FileSystemLoader('templates'))
            
            if not os.path.exists(os.path.join('templates', template_name)):
                raise FileNotFoundError(f"Template file not found: {os.path.abspath(os.path.join('templates', template_name))}")
            
            template = env.get_template(template_name)
            logger.info(f"Template loaded successfully: {template_name}")
            
            result = template.render(**kwargs)
            
            return result
        except FileNotFoundError as e:
            logger.error(f"Template file error: {e}")
            logger.error(f"Current working directory: {os.getcwd()}")
            logger.error(f"Templates directory exists: {os.path.isdir('templates')}")
            if os.path.isdir('templates'):
                logger.error(f"Files in templates directory: {os.listdir('templates')}")
            raise
        except Exception as e:
            logger.error(f"Error rendering template {template_name}: {type(e).__name__}: {e}")
            logger.error(f"Template arguments were: {kwargs}")
            raise
    
    def generate_cloud_init(self):
        """Generate cloud-init configuration"""
        try:
            logger.info("Generating cloud-init configuration")
            
            domain = os.getenv('DOMAIN', 'localhost')
            logger.info(f"Using domain: {domain}")
            
            result = self.render_template('cloud-init.yaml.j2', domain=domain)
            
            return result
        except Exception as e:
            logger.error(f"Failed to generate cloud-init configuration: {type(e).__name__}: {e}")
            logger.error(f"Current working directory: {os.getcwd()}")
            import traceback
            logger.error(f"Traceback:\n{traceback.format_exc()}")
            raise
    
    def get_ssh_keys(self):
        """Get SSH keys and store first key id for subsequent requests"""
        logger.info("Getting SSH keys")
        existing = os.getenv('SSH_KEY_ID')
        if existing:
            try:
                self.ssh_key_id = int(existing)
                logger.info(f"Using existing SSH_KEY_ID: {self.ssh_key_id}")
                return self.ssh_key_id
            except ValueError:
                logger.warning("Invalid SSH_KEY_ID in environment, fetching from API")
        keys = self.client.ssh_keys.get_all()
        if not keys:
            raise RuntimeError("No SSH keys found in Hetzner account")
        self.ssh_key_id = keys[0].id
        logger.info(f"Selected SSH key id: {self.ssh_key_id}")
        return self.ssh_key_id

    
    def wait_for_server(self, server_id, timeout=300):
        """Wait until server is running"""
        start_time = time.time()
        while time.time() - start_time < timeout:
            server = self.client.servers.get_by_id(server_id)
            status = server.status
            logger.info(f"Server status: {status}")
            if status == 'running':
                return server
            time.sleep(10)
        raise TimeoutError("Server failed to start within timeout period")
    
    def create_new_server(self):
        """Create new server instance"""
        logger.info("=== Creating new server ===")

        response = self.client.servers.create(
            name=f"{os.getenv('SERVER_NAME_PREFIX', 'cloud-nas')}-{int(time.time())}",
            server_type=ServerType(name=os.getenv('SERVER_TYPE')),
            image=Image(name=os.getenv('IMAGE')),
            location=Location(name=os.getenv('LOCATION')),
            ssh_keys=[self.client.ssh_keys.get_by_id(self.ssh_key_id)],
            user_data=self.generate_cloud_init(),
            start_after_create=True
        )
        
        self.new_server_id = response.server.id
        logger.info(f"Server created with ID: {self.new_server_id}")
        
        server = self.wait_for_server(self.new_server_id)
        self.new_server_ip = server.public_net.ipv4.ip
        logger.info(f"Server IP: {self.new_server_ip}")
        
        self.wait_for_ssh()
        self.wait_for_cloud_init()
        
        return self.new_server_id, self.new_server_ip
    
    def wait_for_ssh(self, timeout=300):
        """Wait for SSH to become available"""
        logger.info("Waiting for SSH to be ready...")
        start_time = time.time()
        while time.time() - start_time < timeout:
            result = subprocess.run(
                ['ssh', '-i', self.ssh_private_key_path, '-o', 'IdentitiesOnly=yes',
                 '-o', 'StrictHostKeyChecking=no', '-o', 'ConnectTimeout=5',
                 f'root@{self.new_server_ip}', 'echo "SSH Ready"'],
                capture_output=True
            )
            if result.returncode == 0:
                logger.info("SSH is ready")
                return True
            time.sleep(10)
        raise TimeoutError("SSH failed to become available")
    
    def wait_for_cloud_init(self, timeout=600):
        """Wait for cloud-init to finish and Docker to be ready"""
        logger.info("Waiting for cloud-init to complete and Docker to be ready...")
        start_time = time.time()
        while time.time() - start_time < timeout:
            result = subprocess.run(
                ['ssh', '-i', self.ssh_private_key_path, '-o', 'IdentitiesOnly=yes',
                 '-o', 'StrictHostKeyChecking=no', '-o', 'ConnectTimeout=5',
                 f'root@{self.new_server_ip}', 
                 'test -f /var/lib/cloud/instance/boot-finished && docker --version >/dev/null 2>&1 && docker-compose --version >/dev/null 2>&1 && systemctl is-active --quiet docker'],
                capture_output=True
            )
            if result.returncode == 0:
                logger.info("Cloud-init completed, Docker and docker-compose are ready")
                return True
            time.sleep(10)
        raise TimeoutError("Cloud-init or Docker installation failed to complete within timeout period")
    
    def manage_volume(self):
        """Handle volume creation/attachment"""
        logger.info("=== Managing volume ===")
        
        volume_id = os.getenv('VOLUME_ID')
        
        if not volume_id:
            volume_response = self.client.volumes.create(
                name=os.getenv('VOLUME_NAME', 'nas-storage'),
                size=int(os.getenv('VOLUME_SIZE', 1000)),
                location=Location(name=os.getenv('LOCATION')),
                format="ext4"
            )
            volume_response.action.wait_until_finished()
            volume = volume_response.volume
            volume_id = volume.id
            logger.info(f"New volume created: {volume_id}")
        else:
            volume = self.client.volumes.get_by_id(int(volume_id))
            if volume.server is not None:
                logger.info("Detaching volume from old server")
                self.client.volumes.actions.detach(volume)
                time.sleep(10)
        
        volume = self.client.volumes.get_by_id(int(volume_id))
        server = self.client.servers.get_by_id(self.new_server_id)
        logger.info(f"Attaching volume {volume_id} to server {self.new_server_id}")
        action = self.client.volumes.attach(volume, server, automount=True)
        action.wait_until_finished()
        
        self.mount_volume()
        
        return volume_id
    
    def mount_volume(self):
        """Mount the attached volume"""
        logger.info("Mounting volume on new server")
        commands = [
            "mkdir -p /mnt/storage",
            "mount /dev/disk/by-id/scsi-0HC_Volume_* /mnt/storage || true",
            "echo '/dev/disk/by-id/scsi-0HC_Volume_* /mnt/storage ext4 defaults 0 0' >> /etc/fstab",
            "mkdir -p /mnt/storage/{media,photos,config,matrix}",
            "chown -R 1000:1000 /mnt/storage/media /mnt/storage/photos /mnt/storage/config",
            "chmod -R 755 /mnt/storage/media /mnt/storage/photos /mnt/storage/config"
        ]
        for cmd in commands:
            self.run_remote_command(cmd)
    
    def deploy_services(self):
        """Deploy Docker services"""
        logger.info("=== Deploying services ===")
        
        # Generate docker-compose.yml
        compose_content = self.render_template('docker-compose.yml.j2')
        
        # Write locally first
        with open('/tmp/docker-compose.yml', 'w') as f:
            f.write(compose_content)
        
        # Copy to server
        subprocess.run([
            'scp', '-i', self.ssh_private_key_path, '-o', 'IdentitiesOnly=yes',
            '-o', 'StrictHostKeyChecking=no',
            '/tmp/docker-compose.yml',
            f'root@{self.new_server_ip}:/root/'
        ], check=True)
        
        # Start services
        self.run_remote_command('cd /root && docker-compose up -d')
        logger.info("Services deployed, waiting for startup...")
        time.sleep(60)
    
    def run_remote_command(self, command):
        """Execute command on remote server"""
        result = subprocess.run(
            ['ssh', '-i', self.ssh_private_key_path, '-o', 'IdentitiesOnly=yes',
             '-o', 'StrictHostKeyChecking=no', f'root@{self.new_server_ip}', command],
            capture_output=True,
            text=True
        )
        if result.returncode != 0:
            logger.error(f"Command failed: {command}\n{result.stderr}")
        return result
    
    def list_available_volumes(self):
        """Fetch and print available volume names and IDs"""
        logger.info("Fetching available volumes...")
        try:
            volumes = self.client.volumes.get_all()
            if not volumes:
                logger.info("No volumes found in the account")
                return
            logger.info("Available volumes (id -> name):")
            for vol in volumes:
                logger.info(f"  {vol.id} -> {vol.name}")
        except Exception as e:
            logger.warning(f"Failed to list volumes: {e}")
    
    def health_check(self):
        """Perform health checks"""
        logger.info("=== Running health checks ===")
        
        # Copy and run health check script
        subprocess.run([
            'scp', '-i', self.ssh_private_key_path, '-o', 'IdentitiesOnly=yes',
            '-o', 'StrictHostKeyChecking=no',
            'scripts/healthcheck.sh',
            f'root@{self.new_server_ip}:/tmp/'
        ], check=True)
        
        result = self.run_remote_command('bash /tmp/healthcheck.sh')
        
        if result.returncode != 0:
            logger.error("Health check failed!")
            raise Exception("Service health check failed")
        
        logger.info("All health checks passed ✓")
        return True
    
    def cleanup_old_server(self):
        """Remove old server"""
        old_server_id = os.getenv('OLD_SERVER_ID')
        if old_server_id:
            logger.info(f"=== Cleaning up old server {old_server_id} ===")
            try:
                server = self.client.servers.get_by_id(int(old_server_id))
                self.client.servers.delete(server)
                logger.info("Old server deleted successfully")
            except Exception as e:
                logger.warning(f"Failed to delete old server: {e}")
    
    def update_state(self):
        """Update deployment state"""
        state = {
            'server_id': self.new_server_id,
            'server_ip': self.new_server_ip,
            'deployed_at': datetime.now().isoformat()
        }
        with open('.deployment_state.json', 'w') as f:
            json.dump(state, f, indent=2)
        logger.info("Deployment state saved")
    
    def deploy(self):
        """Main deployment workflow"""
        try:
            logger.info("🚀 Starting Cloud NAS deployment")
            
            self.get_ssh_keys()
            self.create_new_server()
            self.list_available_volumes()
            self.manage_volume()
            self.deploy_services()
            self.health_check()
            self.cleanup_old_server()
            self.update_state()
            
            logger.info(f"""
            ✅ Deployment completed successfully!
            
            Server IP: {self.new_server_ip}
            Server ID: {self.new_server_id}
            
            Access your services:
            - Portainer: http://{self.new_server_ip}:9000
            - Jellyfin: http://{self.new_server_ip}:8096
            - Jellyseerr: http://{self.new_server_ip}:5055
            - Prowlarr: http://{self.new_server_ip}:9696
            - Radarr: http://{self.new_server_ip}:7878
            - qBittorrent: http://{self.new_server_ip}:8080
            - Immich: http://{self.new_server_ip}:2283
            """)
            
        except Exception as e:
            logger.error(f"❌ Deployment failed: {e}")
            if self.new_server_id:
                logger.info("Attempting rollback...")
                try:
                    server = self.client.servers.get_by_id(self.new_server_id)
                    self.client.servers.delete(server)
                    logger.info("Rollback completed")
                except:
                    logger.error("Rollback failed - manual cleanup required")
            sys.exit(1)


if __name__ == "__main__":
    deployer = CloudNASDeployer()
    deployer.deploy()