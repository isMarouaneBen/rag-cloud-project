# -----------------------------------------------------------------------------
# Optional virtual machine hosting the EKI backend API (`eki serve`).
# The live demo uses the lab VM `amine-lab-vm` (configured by
# infra/ansible/playbooks/40-deploy-backend.yml), which is not managed here.
# Enable this path only after deciding that this VM becomes the deployment target.
# -----------------------------------------------------------------------------
variable "enable_vm" {
  description = "Create the optional Terraform-managed VM and its network. Disabled by default because the live demo runs on the lab VM."
  type        = bool
  default     = false
}

variable "vm_ssh_allowed_cidr" {
  description = "CIDR allowed to SSH to the optional VM. Null disables the SSH ingress rule."
  type        = string
  default     = null
}

variable "ssh_public_key" {
  description = "Path to the SSH public key used to access the VM."
  type        = string
  default     = "~/.ssh/id_ed25519.pub"
}

resource "azurerm_virtual_network" "main" {
  count               = var.enable_vm ? 1 : 0
  name                = "${local.resource_group_name}-vnet"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  address_space       = ["10.0.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "main" {
  count                = var.enable_vm ? 1 : 0
  name                 = "srv"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main[0].name
  address_prefixes     = ["10.0.1.0/24"]
}

resource "azurerm_public_ip" "main" {
  count               = var.enable_vm ? 1 : 0
  name                = "${local.resource_group_name}-pip"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_security_group" "main" {
  count               = var.enable_vm ? 1 : 0
  name                = "${local.resource_group_name}-nsg"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = local.tags

  dynamic "security_rule" {
    for_each = var.vm_ssh_allowed_cidr == null ? [] : [var.vm_ssh_allowed_cidr]
    content {
      name                       = "ssh"
      priority                   = 100
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_range     = "22"
      source_address_prefix      = security_rule.value
      destination_address_prefix = "*"
    }
  }

  security_rule {
    name                       = "http"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "80"
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "https"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "443"
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "main" {
  count                     = var.enable_vm ? 1 : 0
  subnet_id                 = azurerm_subnet.main[0].id
  network_security_group_id = azurerm_network_security_group.main[0].id
}

resource "azurerm_network_interface" "main" {
  count               = var.enable_vm ? 1 : 0
  name                = "${local.resource_group_name}-nic"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.main[0].id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.main[0].id
  }

  tags = local.tags
}

resource "azurerm_linux_virtual_machine" "main" {
  count               = var.enable_vm ? 1 : 0
  name                = "${local.resource_group_name}-vm"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  size                = "Standard_D2s_v3"
  admin_username      = "azureuser"

  network_interface_ids = [
    azurerm_network_interface.main[0].id,
  ]

  admin_ssh_key {
    username   = "azureuser"
    public_key = file(pathexpand(var.ssh_public_key))
  }

  os_disk {
    name                 = "osdisk"
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 30
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts"
    version   = "latest"
  }

  # The deploy playbook sets AZURE_CLIENT_ID to id-eki-api (as on the lab VM), so the
  # user-assigned identity must be attached; DefaultAzureCredential would fail otherwise.
  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.api.id]
  }

  tags = local.tags
}

resource "azurerm_role_assignment" "vm_openai_user" {
  count                = var.enable_vm ? 1 : 0
  scope                = azurerm_cognitive_account.openai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_linux_virtual_machine.main[0].identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

output "vm_public_ip" {
  value     = try(azurerm_public_ip.main[0].ip_address, null)
  sensitive = false
}

output "vm_private_ip" {
  value = try(azurerm_network_interface.main[0].private_ip_address, null)
}
