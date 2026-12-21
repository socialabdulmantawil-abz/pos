from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models

from core.models import BusinessModel
from organizations.models import Branch


class UserManager(BaseUserManager):
    def create_user(self, employee_number, business, pin, **extra_fields):
        if not employee_number:
            raise ValueError('employee_number is required')
        if not business:
            raise ValueError('business is required')
        if not pin:
            raise ValueError('PIN is required')

        user = self.model(
            employee_number=employee_number,
            business=business,
            **extra_fields,
        )
        user.set_password(pin)
        user.save(using=self._db)
        return user

    def create_superuser(self, employee_number, business, pin, **extra_fields):
        extra_fields.setdefault('role', 'owner')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('must_change_pin', False)
        return self.create_user(employee_number, business, pin, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, BusinessModel):
    ROLE_OWNER = 'owner'
    ROLE_HR = 'hr'
    ROLE_MANAGER = 'manager'
    ROLE_CASHIER = 'cashier'
    ROLE_STOCK_CLERK = 'stock_clerk'
    ROLE_CHOICES = [
        (ROLE_OWNER, 'Owner'),
        (ROLE_HR, 'HR'),
        (ROLE_MANAGER, 'Manager'),
        (ROLE_CASHIER, 'Cashier'),
        (ROLE_STOCK_CLERK, 'Stock clerk'),
    ]

    password = models.CharField(max_length=128, db_column='pin_hash')
    employee_number = models.CharField(max_length=30)
    full_name = models.CharField(max_length=200)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    can_change_prices = models.BooleanField(default=False)
    must_change_pin = models.BooleanField(default=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = 'id'
    REQUIRED_FIELDS = ['employee_number', 'business', 'full_name', 'role']

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'employee_number'],
                name='unique_employee_per_business',
            ),
        ]

    def __str__(self):
        return f'{self.employee_number} - {self.full_name}'


class UserBranch(BusinessModel):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='branch_assignments',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name='user_assignments',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'user', 'branch'],
                name='unique_user_branch_assignment',
            ),
        ]


class EmployeeProfile(BusinessModel):
    STATUS_ONBOARDING = 'onboarding'
    STATUS_ACTIVE = 'active'
    STATUS_ON_LEAVE = 'on_leave'
    STATUS_TERMINATED = 'terminated'
    STATUS_CHOICES = [
        (STATUS_ONBOARDING, 'Onboarding'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_ON_LEAVE, 'On leave'),
        (STATUS_TERMINATED, 'Terminated'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.PROTECT,
        related_name='employee_profile',
    )
    date_of_birth = models.DateField(null=True, blank=True)
    present_address = models.TextField(blank=True)
    permanent_address = models.TextField(blank=True)
    mobile_number = models.CharField(max_length=20, blank=True)
    email_address = models.EmailField(blank=True)
    government_id_type = models.CharField(max_length=80, blank=True)
    government_id_number = models.CharField(max_length=80, blank=True)
    emergency_contact_name = models.CharField(max_length=200, blank=True)
    emergency_contact_relationship = models.CharField(max_length=100, blank=True)
    emergency_contact_number = models.CharField(max_length=20, blank=True)
    sss_number = models.CharField(max_length=20, blank=True)
    philhealth_number = models.CharField(max_length=20, blank=True)
    pagibig_mid_number = models.CharField(max_length=20, blank=True)
    bir_tin = models.CharField(max_length=20, blank=True)
    position = models.CharField(max_length=120, blank=True)
    department = models.CharField(max_length=120, blank=True)
    date_hired = models.DateField(null=True, blank=True)
    employment_status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ONBOARDING,
    )
    is_draft = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=['business', 'employment_status'])]


class EmployeeDocument(BusinessModel):
    employee = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='private_documents',
    )
    uploaded_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='uploaded_employee_documents',
    )
    filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    file_size = models.PositiveIntegerField()
    content = models.BinaryField()


class EmployeeProfileAudit(BusinessModel):
    employee = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='profile_audit_events',
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='employee_profile_audit_events',
    )
    action = models.CharField(max_length=40)
    changed_fields = models.JSONField(default=list)

# Create your models here.
