-- SCERT Secret Santa schema (SQL Server). Idempotent: safe to run repeatedly.
-- Batches are separated by lines containing only GO.

IF OBJECT_ID('dbo.Admins', 'U') IS NULL
CREATE TABLE dbo.Admins (
    AdminId       INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Admins PRIMARY KEY,
    Username      NVARCHAR(50)  NOT NULL CONSTRAINT UQ_Admins_Username UNIQUE,
    PasswordHash  NVARCHAR(255) NOT NULL,
    TokenVersion  INT           NOT NULL CONSTRAINT DF_Admins_TokenVersion DEFAULT 1,
    CreatedAt     DATETIME2(0)  NOT NULL CONSTRAINT DF_Admins_CreatedAt DEFAULT SYSUTCDATETIME(),
    LastLoginAt   DATETIME2(0)  NULL
);
GO

IF OBJECT_ID('dbo.Events', 'U') IS NULL
CREATE TABLE dbo.Events (
    EventId    INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Events PRIMARY KEY,
    Name       NVARCHAR(150) NOT NULL,
    Status     NVARCHAR(20)  NOT NULL CONSTRAINT DF_Events_Status DEFAULT N'Draft'
               CONSTRAINT CK_Events_Status CHECK (Status IN (N'Draft', N'Open', N'Closed')),
    CreatedAt  DATETIME2(0)  NOT NULL CONSTRAINT DF_Events_CreatedAt DEFAULT SYSUTCDATETIME(),
    OpenedAt   DATETIME2(0)  NULL,
    ClosedAt   DATETIME2(0)  NULL
);
GO

IF OBJECT_ID('dbo.Employees', 'U') IS NULL
CREATE TABLE dbo.Employees (
    EmployeeId  INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Employees PRIMARY KEY,
    EventId     INT           NOT NULL CONSTRAINT FK_Employees_Events REFERENCES dbo.Events(EventId),
    EmpCode     NVARCHAR(50)  NOT NULL CONSTRAINT UQ_Employees_EmpCode UNIQUE,  -- Employee ID (login name)
    FullName    NVARCHAR(150) NOT NULL,
    SerialNo    INT           NOT NULL CONSTRAINT CK_Employees_SerialNo CHECK (SerialNo > 0),
    CreatedAt   DATETIME2(0)  NOT NULL CONSTRAINT DF_Employees_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_Employees_Event_Serial UNIQUE (EventId, SerialNo)
);
GO

IF OBJECT_ID('dbo.EmployeeCredentials', 'U') IS NULL
CREATE TABLE dbo.EmployeeCredentials (
    EmployeeId          INT NOT NULL CONSTRAINT PK_EmployeeCredentials PRIMARY KEY
                        CONSTRAINT FK_EmployeeCredentials_Employees REFERENCES dbo.Employees(EmployeeId) ON DELETE CASCADE,
    -- NULL = still on the initial password (the Employee ID); must be changed at first login.
    PasswordHash        NVARCHAR(255) NULL,
    MustChangePassword  BIT          NOT NULL CONSTRAINT DF_EmpCred_MustChange DEFAULT 1,
    TokenVersion        INT          NOT NULL CONSTRAINT DF_EmpCred_TokenVersion DEFAULT 1,
    PasswordChangedAt   DATETIME2(0) NULL,
    LastLoginAt         DATETIME2(0) NULL
);
GO

-- Each visible Santa number secretly points to one gift recipient (random permutation).
IF OBJECT_ID('dbo.SantaNumbers', 'U') IS NULL
CREATE TABLE dbo.SantaNumbers (
    NumberId             INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_SantaNumbers PRIMARY KEY,
    EventId              INT NOT NULL CONSTRAINT FK_SantaNumbers_Events REFERENCES dbo.Events(EventId),
    SantaNumber          INT NOT NULL,
    RecipientEmployeeId  INT NOT NULL CONSTRAINT FK_SantaNumbers_Recipient REFERENCES dbo.Employees(EmployeeId),
    CONSTRAINT UQ_SantaNumbers_Event_Number UNIQUE (EventId, SantaNumber),
    CONSTRAINT UQ_SantaNumbers_Recipient UNIQUE (RecipientEmployeeId),
    CONSTRAINT UQ_SantaNumbers_Number_Recipient UNIQUE (NumberId, RecipientEmployeeId)
);
GO

-- One row per confirmed pick. Unique constraints make double-picks impossible at the database level.
IF OBJECT_ID('dbo.Selections', 'U') IS NULL
CREATE TABLE dbo.Selections (
    SelectionId          INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Selections PRIMARY KEY,
    EventId              INT NOT NULL CONSTRAINT FK_Selections_Events REFERENCES dbo.Events(EventId),
    GiverEmployeeId      INT NOT NULL CONSTRAINT FK_Selections_Giver REFERENCES dbo.Employees(EmployeeId),
    NumberId             INT NOT NULL,
    RecipientEmployeeId  INT NOT NULL,
    SelectedAt           DATETIME2(0) NOT NULL CONSTRAINT DF_Selections_SelectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_Selections_Giver     UNIQUE (GiverEmployeeId),
    CONSTRAINT UQ_Selections_Number    UNIQUE (NumberId),
    CONSTRAINT UQ_Selections_Recipient UNIQUE (RecipientEmployeeId),
    CONSTRAINT CK_Selections_NotSelf   CHECK (GiverEmployeeId <> RecipientEmployeeId),
    -- The recipient stored must be the one that number actually maps to.
    CONSTRAINT FK_Selections_Number FOREIGN KEY (NumberId, RecipientEmployeeId)
        REFERENCES dbo.SantaNumbers (NumberId, RecipientEmployeeId)
);
GO

IF OBJECT_ID('dbo.AuditLog', 'U') IS NULL
CREATE TABLE dbo.AuditLog (
    AuditId    INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_AuditLog PRIMARY KEY,
    Actor      NVARCHAR(100) NOT NULL,
    Action     NVARCHAR(50)  NOT NULL,
    Details    NVARCHAR(500) NULL,
    CreatedAt  DATETIME2(0)  NOT NULL CONSTRAINT DF_AuditLog_CreatedAt DEFAULT SYSUTCDATETIME()
);
GO

-- Optional selection window (UTC). Picking is allowed only while Status = 'Open' and now is inside the window.
IF COL_LENGTH('dbo.Events', 'StartsAt') IS NULL
    ALTER TABLE dbo.Events ADD StartsAt DATETIME2(0) NULL;
GO
IF COL_LENGTH('dbo.Events', 'EndsAt') IS NULL
    ALTER TABLE dbo.Events ADD EndsAt DATETIME2(0) NULL;
GO
IF OBJECT_ID('dbo.CK_Events_Window', 'C') IS NULL
    ALTER TABLE dbo.Events ADD CONSTRAINT CK_Events_Window
        CHECK (StartsAt IS NULL OR EndsAt IS NULL OR EndsAt > StartsAt);
GO
